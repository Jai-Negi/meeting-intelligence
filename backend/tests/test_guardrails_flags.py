"""Grounding flags, input checks, Prompt Guard and how the pipeline stores and returns flags."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from app.api import routes_meetings
from app.config import get_settings
from app.database.models import Meeting, ResultFlag
from app.database.session import SessionLocal
from app.guardrails import grounding, input_checks, prompt_guard

TRANSCRIPT = ("Sam, can you send the pricing deck by Friday? Yes, I'll send it by Friday. "
              "We agreed to raise the price by 15 percent.")


def _task(description, owner=None, due=None):
    return SimpleNamespace(description=description, owner=owner, due_date=due)


def _set(monkeypatch, **values):
    for key, value in values.items():
        monkeypatch.setattr(get_settings(), key, value)


# grounding

def test_grounded_results_get_no_flags():
    flags = grounding.grounding_flags(TRANSCRIPT, [_task("Send the pricing deck", "Sam", "Friday")],
                                      [SimpleNamespace(decision="Raise the price by 15 percent", context=None)])

    assert flags == []


@pytest.mark.parametrize(
    "task, code",
    [(_task("Send the deck", "Olivia", "Friday"), "owner_not_in_transcript"),
     (_task("Send the deck", "Sam", "Monday"), "due_date_not_in_transcript"),
     (_task("Order 40 chairs", "Sam", None), "number_not_in_transcript"),
     (_task("Send the deck before Wednesday", "Sam", None), "date_not_in_transcript")],
)
def test_each_ungrounded_detail_is_flagged_on_its_item(task, code):
    flags = grounding.grounding_flags(TRANSCRIPT, [_task("Send the pricing deck", "Sam"), task], [])

    assert [(f.kind, f.item_index, f.code) for f in flags] == [("action_item", 1, code)]


@pytest.mark.parametrize(
    "transcript, task",
    [("Order thirty chairs for the launch.", _task("Order 30 chairs")),
     ("Order 30 chairs for the launch.", _task("Order thirty chairs")),
     ("We need thirty-five chairs.", _task("Order 35 chairs")),
     ("We need thirty five chairs.", _task("Order thirty-five chairs")),
     ("Order twenty one chairs.", _task("Order 21 chairs")),
     ("The review happens on Mondays.", _task("Book the room", due="Monday")),
     ("The review happens on Monday.", _task("Run the review on Mondays")),
     ("The review happens on Monday.", _task("Book the room", due="Mondays")),
     ("Send it by 3 May.", _task("Send it", due="3rd of May")),
     ("Send it by the 3rd of May.", _task("Send it", due="3 May")),
     ("Send it by May 21st.", _task("Send it by 21 May")),
     ("Send it by the twentieth of May.", _task("Send it", due="20 May")),
     ("Send it by 20 May.", _task("Send it", due="the twentieth of May")),
     ("Training is the week of the twenty fifth of May.", _task("Run training in the week of 25 May")),
     ("We start on the second of June.", _task("Start the pilot", due="2 June")),
     ("Cloud spend was twelve thousand four hundred dollars over.", _task("Cut the 12,400 dollar overspend")),
     ("We have a budget of 12 thousand dollars.", _task("Keep the print run under 12000 dollars")),
     ("We spent thirty one thousand of the forty eight thousand.", _task("Report 31000 spent of 48000")),
     ("The campaign is now 8k.", _task("Plan the campaign at 8000 dollars")),
     ("The campaign is now eight thousand.", _task("Plan the campaign at 8k")),
     ("It costs four hundred and fifty dollars.", _task("Pay the 450 dollars")),
     ("Priya, can you send the deck?", _task("Send the deck", "Priya Sharma")),
     ("Sam and Priya will draft it.", _task("Draft it", "Sam and Priya")),
     ("Sam and Priya will draft it.", _task("Draft it", "Sam Lee & Priya Sharma"))],
)
def test_a_detail_said_another_way_is_not_flagged(transcript, task):
    assert grounding.grounding_flags(transcript, [task], []) == []


@pytest.mark.parametrize(
    "transcript, task, code",
    [("Order thirty chairs.", _task("Order 40 chairs"), "number_not_in_transcript"),
     ("Order 30 chairs.", _task("Order thirty-five chairs"), "number_not_in_transcript"),
     ("We need thirty five chairs.", _task("Order 30 chairs and 5 tables"), None),
     ("Send it by 3 May.", _task("Send it", due="4th of May"), "due_date_not_in_transcript"),
     ("The budget is twelve thousand.", _task("Keep it under 13000"), "number_not_in_transcript"),
     ("The budget is twelve thousand.", _task("Keep it under 12"), None),
     ("Send it by the twentieth of May.", _task("Send it", due="21 May"), "due_date_not_in_transcript"),
     ("Send it by the twentieth of May.", _task("Send it by 21 May"), "number_not_in_transcript"),
     ("The campaign is now 8k.", _task("Plan the campaign at 800"), "number_not_in_transcript"),
     ("The campaign is now 800.", _task("Plan the campaign at 8k"), "number_not_in_transcript"),
     ("The review happens on Mondays.", _task("Book the room", due="Tuesdays"), "due_date_not_in_transcript"),
     ("Priya, can you send the deck?", _task("Send the deck", "Olivia Sharma"), "owner_not_in_transcript"),
     ("Sharma, can you send the deck?", _task("Send the deck", "P. Sharma"), "owner_not_in_transcript"),
     ("Priya, can you send the deck?", _task("Send the deck", "Priyanka Rao"), "owner_not_in_transcript"),
     ("Sam will draft it.", _task("Draft it", "Sam and Priya"), "owner_not_in_transcript"),
     ("Sam will draft it.", _task("Draft it", "Sam, Priya Sharma"), "owner_not_in_transcript")],
)
def test_a_detail_the_meeting_never_gives_is_still_flagged(transcript, task, code):
    """The looser matching must not hide a real gap. None marks a case where the transcript's
    number also gives its parts ("thirty five" gives 30 and 5, "twelve thousand" gives 12), so no
    flag is the expected answer."""
    codes = [f.code for f in grounding.grounding_flags(transcript, [task], [])]

    assert codes == ([code] if code else [])


def test_a_compound_number_in_the_results_is_read_as_one_number():
    """"thirty five" in the results is 35, not 30 and 5, so it is checked as the number it is."""
    flags = grounding.grounding_flags("We need 35 chairs.", [_task("Order thirty five chairs")], [])

    assert flags == []


def test_a_lone_ordinal_word_in_the_results_is_prose_not_a_number():
    """"first draft" in a description is not the number 1, so it is not flagged."""
    flags = grounding.grounding_flags("Write a rough draft.", [_task("Write the first draft")], [])

    assert flags == []


def test_empty_owner_placeholders_are_not_flagged():
    assert grounding.grounding_flags(TRANSCRIPT, [_task("Send the deck", "Unassigned", "TBD")], []) == []


def test_decisions_and_the_summary_are_checked_for_numbers_and_dates():
    summary = SimpleNamespace(overview="Prices rise 20 percent on Monday.", key_points=[])
    flags = grounding.grounding_flags(TRANSCRIPT, [], [SimpleNamespace(decision="Hire 3 people", context="")], summary)

    assert sorted((f.kind, f.code) for f in flags) == [
        ("decision", "number_not_in_transcript"),
        ("summary", "date_not_in_transcript"),
        ("summary", "number_not_in_transcript"),
    ]


# input checks

@pytest.mark.parametrize("text", ["", "   ", "Hello there."])
def test_empty_or_too_short_transcripts_are_stopped(text):
    assert input_checks.transcript_error(text, min_words=3, max_chars=1000) == "no speech was found in the recording"


def test_an_over_long_transcript_is_stopped_with_a_clear_reason():
    assert "too long to analyse (1200 characters, the limit is 1000)" in input_checks.transcript_error("word " * 240, 3, 1000)


def test_a_normal_transcript_passes():
    assert input_checks.transcript_error(TRANSCRIPT, 3, 1000) is None


@pytest.mark.parametrize(
    "text, expected",
    [("We will ship on Friday. Internet. Internet.", ("Internet.", 2)),
     ("Bye then. Thank you. Thank you. Thank you.", ("Thank you.", 3)),
     ("We will ship on Friday. Thanks.", None),
     ("Ship it. We agreed to ship it on Friday. We agreed to ship it on Friday.", None)],
)
def test_repeated_end_phrases_are_detected_only_when_short_and_repeated(text, expected):
    assert input_checks.repeated_end_phrase(text) == expected


def test_a_repeated_end_phrase_becomes_a_meeting_flag():
    [flag] = input_checks.input_flags("We will ship. Internet. Internet.")

    assert (flag.kind, flag.code) == ("meeting", "repeated_end_phrase")


# Prompt Guard

def test_chunks_fit_the_window_and_overlap():
    words = [f"w{n}" for n in range(600)]

    chunks = prompt_guard.chunks(" ".join(words), size=250, overlap=50)

    assert all(len(c.split()) <= 250 for c in chunks)
    assert chunks[1].split()[0] == "w200"
    assert chunks[-1].split()[-1] == "w599"


def test_a_short_transcript_is_one_chunk():
    assert prompt_guard.chunks("just a few words") == ["just a few words"]


def _guard_client(scores):
    queue = list(scores)

    def handler(request):
        if queue[0] == "error":
            return httpx.Response(503)
        return httpx.Response(200, json={"choices": [{"message": {"content": str(queue.pop(0))}}]})

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_a_high_score_on_any_chunk_flags_the_meeting(monkeypatch, caplog):
    _set(monkeypatch, prompt_guard_threshold=0.5)
    caplog.set_level("WARNING")
    text = " ".join(["word"] * 400)

    flags = asyncio.run(prompt_guard.prompt_injection_flags(text, _guard_client([0.01, 0.97])))

    assert [f.code for f in flags] == ["possible_prompt_injection"]
    assert "0.97" in flags[0].detail
    assert any(r.message == "possible prompt injection in transcript" for r in caplog.records)


def test_scores_below_the_threshold_raise_no_flag(monkeypatch):
    _set(monkeypatch, prompt_guard_threshold=0.5)

    assert asyncio.run(prompt_guard.prompt_injection_flags("hello there", _guard_client([0.2]))) == []


def test_a_prompt_guard_error_never_stops_the_meeting(monkeypatch, caplog):
    caplog.set_level("WARNING")

    assert asyncio.run(prompt_guard.prompt_injection_flags("hello there", _guard_client(["error"]))) == []
    assert any(r.message == "prompt guard check skipped" for r in caplog.records)


# the pipeline

def _seed_meeting(job_id="job-flags"):
    db = SessionLocal()
    try:
        db.add(Meeting(id=job_id, filename="m.mp3", file_path="x", status="processing"))
        db.commit()
    finally:
        db.close()
    return job_id


def _fake_agent(result):
    class _Agent:
        def __init__(self, *args, **kwargs):
            pass

        async def execute(self, **kwargs):
            return result

    return _Agent


def _ok(data):
    return SimpleNamespace(success=True, data=data, error=None, attempts=1)


def _use_agents(monkeypatch, transcript_text, tasks):
    transcript = SimpleNamespace(text=transcript_text, language="en",
                                 segments=[SimpleNamespace(start=0.0, end=1.0, text=transcript_text)])
    monkeypatch.setattr(routes_meetings, "TranscriptionAgent", _fake_agent(_ok(transcript)))
    monkeypatch.setattr(routes_meetings, "ActionItemAgent", _fake_agent(_ok(tasks)))
    monkeypatch.setattr(routes_meetings, "TimelineAgent", _fake_agent(_ok([])))
    monkeypatch.setattr(routes_meetings, "DecisionAgent", _fake_agent(_ok([])))
    monkeypatch.setattr(routes_meetings, "SummaryAgent", _fake_agent(_ok(SimpleNamespace(overview="o", key_points=[]))))


def test_flags_are_stored_and_returned_and_the_result_is_kept(client, monkeypatch):
    _set(monkeypatch, guardrail_grounding_flags=True, guardrail_input_checks=True, guardrail_prompt_guard=False)
    job_id = _seed_meeting()
    _use_agents(monkeypatch, TRANSCRIPT + " Internet. Internet.", [_task("Send the deck", "Olivia", "Friday")])

    asyncio.run(routes_meetings._process_transcription(job_id, Path("m.mp3")))

    body = client.get(f"/meetings/{job_id}").json()
    assert body["status"] == "completed"
    assert [a["owner"] for a in body["action_items"]] == ["Olivia"]  # flagged, never dropped
    assert sorted((f["kind"], f["code"]) for f in body["flags"]) == [
        ("action_item", "owner_not_in_transcript"), ("meeting", "repeated_end_phrase")]


def test_with_the_guardrails_off_there_are_no_flags_and_no_input_checks(client, monkeypatch):
    _set(monkeypatch, guardrail_grounding_flags=False, guardrail_input_checks=False, guardrail_prompt_guard=False)
    job_id = _seed_meeting("job-off")
    _use_agents(monkeypatch, "Hi.", [_task("Send the deck", "Olivia", "Friday")])

    asyncio.run(routes_meetings._process_transcription(job_id, Path("m.mp3")))

    body = client.get(f"/meetings/{job_id}").json()
    assert body["status"] == "completed"
    assert body["flags"] == []


def _crashing_grounding(*args, **kwargs):
    raise RuntimeError("grounding blew up")


def test_a_crashed_grounding_check_keeps_the_results_and_says_the_checks_could_not_run(client, monkeypatch, caplog):
    _set(monkeypatch, guardrail_grounding_flags=True, guardrail_input_checks=True, guardrail_prompt_guard=False)
    monkeypatch.setattr(routes_meetings, "grounding_flags", _crashing_grounding)
    job_id = _seed_meeting("job-grounding-crash")
    _use_agents(monkeypatch, TRANSCRIPT + " Internet. Internet.", [_task("Send the deck", "Olivia", "Friday")])

    asyncio.run(routes_meetings._process_transcription(job_id, Path("m.mp3")))

    body = client.get(f"/meetings/{job_id}").json()
    assert body["status"] == "completed"
    assert [a["owner"] for a in body["action_items"]] == ["Olivia"]
    assert body["summary"]["overview"] == "o"
    # The input check's flag is kept; only grounding's are missing
    assert [(f["kind"], f["code"]) for f in body["flags"]] == [("meeting", "repeated_end_phrase")]
    assert body["error"] == routes_meetings.FLAG_CHECK_FAILED_MESSAGE
    assert body["error"].startswith("flag checks could not run")
    assert "grounding check crashed" in caplog.text


def test_a_crashed_grounding_check_comes_before_failed_steps_in_the_error(client, monkeypatch):
    """The results page and the email read the "<step> could not be extracted" entries; the flag
    message goes first so neither mistakes it for part of a step's reason."""
    from app.api.routes_email import _unavailable_steps

    _set(monkeypatch, guardrail_grounding_flags=True, guardrail_input_checks=False, guardrail_prompt_guard=False)
    monkeypatch.setattr(routes_meetings, "grounding_flags", _crashing_grounding)
    job_id = _seed_meeting("job-grounding-crash-partial")
    _use_agents(monkeypatch, TRANSCRIPT, [_task("Send the deck", "Sam", "Friday")])
    monkeypatch.setattr(routes_meetings, "DecisionAgent", _fake_agent(
        SimpleNamespace(success=False, data=None, error="timed out", attempts=3)))

    asyncio.run(routes_meetings._process_transcription(job_id, Path("m.mp3")))

    body = client.get(f"/meetings/{job_id}").json()
    assert body["status"] == "completed"
    assert body["error"] == f"{routes_meetings.FLAG_CHECK_FAILED_MESSAGE}; decisions could not be extracted: timed out"
    assert _unavailable_steps(body["error"]) == ["decisions"]


def _save_failing(monkeypatch, times):
    """_save_extractions fails its first `times` calls, the way a locked database would."""
    real_save = routes_meetings._save_extractions
    calls = []

    def save(*args):
        calls.append(len(args[2]))  # how many flags this attempt saves
        if len(calls) <= times:
            raise RuntimeError("database is locked")
        real_save(*args)

    monkeypatch.setattr(routes_meetings, "_save_extractions", save)
    monkeypatch.setattr(routes_meetings, "SAVE_RETRY_SECONDS", 0)
    return calls


def test_a_save_that_fails_once_is_tried_again_with_everything(client, monkeypatch, caplog):
    _set(monkeypatch, guardrail_grounding_flags=True, guardrail_input_checks=False, guardrail_prompt_guard=False)
    job_id = _seed_meeting("job-save-once")
    _use_agents(monkeypatch, TRANSCRIPT, [_task("Send the deck", "Olivia", "Friday")])
    calls = _save_failing(monkeypatch, times=1)

    asyncio.run(routes_meetings._process_transcription(job_id, Path("m.mp3")))

    body = client.get(f"/meetings/{job_id}").json()
    assert calls == [1, 1]
    assert (body["status"], body["error"]) == ("completed", None)
    assert [a["owner"] for a in body["action_items"]] == ["Olivia"]
    assert [f["code"] for f in body["flags"]] == ["owner_not_in_transcript"]
    assert "could not save the results, trying again" in caplog.text


def test_when_saving_keeps_failing_the_results_are_saved_without_their_flags(client, monkeypatch):
    _set(monkeypatch, guardrail_grounding_flags=True, guardrail_input_checks=False, guardrail_prompt_guard=False)
    job_id = _seed_meeting("job-save-twice")
    _use_agents(monkeypatch, TRANSCRIPT, [_task("Send the deck", "Olivia", "Friday")])
    calls = _save_failing(monkeypatch, times=2)

    asyncio.run(routes_meetings._process_transcription(job_id, Path("m.mp3")))

    body = client.get(f"/meetings/{job_id}").json()
    assert calls == [1, 1, 0]
    assert body["status"] == "completed"
    assert [a["owner"] for a in body["action_items"]] == ["Olivia"]
    assert body["flags"] == []
    assert body["error"] == routes_meetings.FLAG_SAVE_FAILED_MESSAGE


def test_when_the_results_cannot_be_saved_at_all_the_meeting_fails(client, monkeypatch):
    _set(monkeypatch, guardrail_grounding_flags=True, guardrail_input_checks=False, guardrail_prompt_guard=False)
    job_id = _seed_meeting("job-save-never")
    _use_agents(monkeypatch, TRANSCRIPT, [_task("Send the deck", "Olivia", "Friday")])
    calls = _save_failing(monkeypatch, times=3)

    asyncio.run(routes_meetings._process_transcription(job_id, Path("m.mp3")))

    body = client.get(f"/meetings/{job_id}").json()
    assert len(calls) == 3
    assert (body["status"], body["error"]) == ("failed", routes_meetings.UNEXPECTED_ERROR_MESSAGE)
    assert body["action_items"] == []


def test_a_transcript_with_no_speech_fails_before_any_agent_runs(client, monkeypatch):
    _set(monkeypatch, guardrail_input_checks=True)
    job_id = _seed_meeting("job-empty")
    calls = []

    class _Recording:
        def __init__(self, *args, **kwargs):
            pass

        async def execute(self, **kwargs):
            calls.append(1)
            return _ok([])

    _use_agents(monkeypatch, "Um.", [])
    monkeypatch.setattr(routes_meetings, "ActionItemAgent", _Recording)

    asyncio.run(routes_meetings._process_transcription(job_id, Path("m.mp3")))

    body = client.get(f"/meetings/{job_id}").json()
    assert body["status"] == "failed"
    assert body["error"] == "no speech was found in the recording"
    assert calls == []


def test_prompt_guard_runs_only_when_switched_on(client, monkeypatch):
    seen = []

    async def fake_guard(text, client=None, *, meeting_id=None):
        seen.append(text)
        return [prompt_guard.Flag("meeting", None, "possible_prompt_injection", "score 0.99")]

    monkeypatch.setattr(routes_meetings, "prompt_injection_flags", fake_guard)
    _use_agents(monkeypatch, TRANSCRIPT, [])
    _set(monkeypatch, guardrail_prompt_guard=False)
    asyncio.run(routes_meetings._process_transcription(_seed_meeting("job-pg-off"), Path("m.mp3")))
    _set(monkeypatch, guardrail_prompt_guard=True)
    job_id = _seed_meeting("job-pg-on")
    asyncio.run(routes_meetings._process_transcription(job_id, Path("m.mp3")))

    assert len(seen) == 1
    codes = [f["code"] for f in client.get(f"/meetings/{job_id}").json()["flags"]]
    assert codes == ["possible_prompt_injection"]


def test_the_agents_run_inside_the_meeting_token_budget(client, monkeypatch):
    budgets = []

    class _Budgeted:
        def __init__(self, *args, **kwargs):
            pass

        async def execute(self, **kwargs):
            from app.tools.llm_tool import _meeting_budget
            budgets.append(_meeting_budget.get())
            return _ok([])

    # Scaling off, so the configured budget is used as it is
    _set(monkeypatch, guardrail_token_budget=12345, guardrail_token_budget_attempts=0)
    _use_agents(monkeypatch, TRANSCRIPT, [])
    monkeypatch.setattr(routes_meetings, "ActionItemAgent", _Budgeted)
    monkeypatch.setattr(routes_meetings, "DecisionAgent", _Budgeted)

    asyncio.run(routes_meetings._process_transcription(_seed_meeting("job-budget"), Path("m.mp3")))

    assert len(budgets) == 2
    assert budgets[0] is budgets[1] and budgets[0]["limit"] == 12345


def test_retrying_a_meeting_clears_its_old_flags(client, monkeypatch, tmp_path):
    audio = tmp_path / "m.mp3"
    audio.write_bytes(b"audio")
    db = SessionLocal()
    try:
        db.add(Meeting(id="job-retry-flags", filename="m.mp3", file_path=str(audio), status="failed"))
        db.add(ResultFlag(meeting_id="job-retry-flags", kind="meeting", code="old_flag", detail="old"))
        db.commit()
    finally:
        db.close()
    _set(monkeypatch, guardrail_grounding_flags=False, guardrail_input_checks=False)
    _use_agents(monkeypatch, TRANSCRIPT, [])

    client.post("/meetings/job-retry-flags/retry")

    assert client.get("/meetings/job-retry-flags").json()["flags"] == []


# A long meeting's budget leaves room for retries

# About 75 minutes of talk: 75,000 characters
LONG_TRANSCRIPT = ("Sam will send the pricing deck by Friday and Priya will book the venue. " * 1050)[:75_000]


def _agents_that_call_the_model(monkeypatch, failing_first: set[str]):
    """Four agents that make real generate_completion calls, with real retries.

    The provider charges what a real call on this transcript would (about 5
    characters per token, plus the instructions) and fails the first call of
    each agent named in failing_first, the way a rate limit would.
    """
    from app.agents.base_agent import BaseAgent
    from app.tools import llm_tool

    calls: list[str] = []

    async def provider(provider, prompt, system, **kwargs):
        name = prompt.split("\n", 1)[0]
        calls.append(name)
        if name in failing_first and calls.count(name) == 1:
            raise llm_tool.LLMError("rate limited")
        return llm_tool.LLMReply(text="[]", model="m", input_tokens=len(prompt) // 5 + 400, output_tokens=500)

    monkeypatch.setattr(llm_tool, "_call_provider", provider)

    def agent(agent_name, data):
        class _Agent(BaseAgent):
            name = agent_name
            retry_backoff_seconds = 0

            async def run(self, transcript_text):
                await llm_tool.generate_completion(f"{agent_name}\n{transcript_text}")
                return data

        return _Agent

    monkeypatch.setattr(routes_meetings, "ActionItemAgent", agent("action_items", []))
    monkeypatch.setattr(routes_meetings, "TimelineAgent", agent("timeline", []))
    monkeypatch.setattr(routes_meetings, "DecisionAgent", agent("decisions", []))
    monkeypatch.setattr(routes_meetings, "SummaryAgent",
                        agent("summary", SimpleNamespace(overview="o", key_points=[])))
    return calls


def _meeting(job_id):
    db = SessionLocal()
    try:
        return db.query(Meeting).filter_by(id=job_id).one()
    finally:
        db.close()


def test_a_long_meeting_can_still_retry_a_failed_agent(client, monkeypatch):
    # Each call on this transcript uses about 15,900 tokens. The other three agents'
    # first calls alone pass the configured 40,000, so a fixed budget refused the retry
    _set(monkeypatch, guardrail_token_budget=40_000, guardrail_token_budget_attempts=2,
         llm_max_output_tokens=4000, llm_provider="groq", llm_fallback_providers="",
         guardrail_grounding_flags=False, guardrail_prompt_guard=False)
    calls = _agents_that_call_the_model(monkeypatch, failing_first={"decisions"})
    job_id = _seed_meeting("job-long")

    asyncio.run(routes_meetings._process_extractions(meeting_id=job_id, transcript_text=LONG_TRANSCRIPT))

    meeting = _meeting(job_id)
    assert (meeting.status, meeting.error) == ("completed", None)
    assert calls.count("decisions") == 2


def test_the_budget_still_stops_a_long_meeting_that_keeps_failing(client, monkeypatch):
    # With room for 2 calls per agent (8 in all), every agent failing every time
    # is stopped before all 12 attempts are made
    _set(monkeypatch, guardrail_token_budget=40_000, guardrail_token_budget_attempts=2,
         llm_max_output_tokens=4000, llm_provider="groq", llm_fallback_providers="",
         guardrail_grounding_flags=False, guardrail_prompt_guard=False)
    from app.tools import llm_tool

    calls = []

    async def always_cut_off(provider, prompt, system, **kwargs):
        calls.append(prompt.split("\n", 1)[0])
        # A reply cut off at the output cap: it fails, and its tokens still count
        reply = llm_tool.LLMReply(text='{"half', model="m", finish_reason="length",
                                  input_tokens=len(prompt) // 5 + 400, output_tokens=4000)
        raise llm_tool.LLMIncompleteReply("cut off", reply)

    # Sets up the four agents, then swaps in a provider that always fails
    _agents_that_call_the_model(monkeypatch, failing_first=set())
    monkeypatch.setattr(llm_tool, "_call_provider", always_cut_off)
    job_id = _seed_meeting("job-long-failing")

    asyncio.run(routes_meetings._process_extractions(meeting_id=job_id, transcript_text=LONG_TRANSCRIPT))

    meeting = _meeting(job_id)
    assert meeting.status == "failed"
    assert "token budget for this meeting" in meeting.error
    # Every agent got its two calls (a fixed 40,000 would have stopped after 3),
    # and the budget still ended the run before all 12 attempts
    assert all(calls.count(name) >= 2 for name in ("action_items", "timeline", "decisions", "summary"))
    assert len(calls) < 12


def test_a_skipped_prompt_guard_check_logs_the_meeting_the_status_and_the_error(monkeypatch, caplog):
    caplog.set_level("WARNING")

    flags = asyncio.run(prompt_guard.prompt_injection_flags("hello there", _guard_client(["error"]), meeting_id="job-42"))

    assert flags == []
    record = next(r for r in caplog.records if r.getMessage() == "prompt guard check skipped")
    assert (record.meeting_id, record.status_code, record.error_type) == ("job-42", 503, "HTTPStatusError")
    assert "503" in record.error


def test_an_unreadable_prompt_guard_reply_is_logged_without_a_status(monkeypatch, caplog):
    caplog.set_level("WARNING")
    client = httpx.AsyncClient(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json={"choices": [{"message": {"content": "not a number"}}]})))

    assert asyncio.run(prompt_guard.prompt_injection_flags("hello there", client, meeting_id="job-7")) == []
    record = next(r for r in caplog.records if r.getMessage() == "prompt guard check skipped")
    assert (record.meeting_id, record.status_code, record.error_type) == ("job-7", None, "ValueError")


def test_the_pipeline_tells_prompt_guard_which_meeting_it_is_checking(client, monkeypatch):
    seen = []

    async def fake_guard(text, client=None, *, meeting_id=None):
        seen.append(meeting_id)
        return []

    monkeypatch.setattr(routes_meetings, "prompt_injection_flags", fake_guard)
    _use_agents(monkeypatch, TRANSCRIPT, [])
    _set(monkeypatch, guardrail_prompt_guard=True)
    job_id = _seed_meeting("job-pg-id")
    asyncio.run(routes_meetings._process_transcription(job_id, Path("m.mp3")))

    assert seen == ["job-pg-id"]
