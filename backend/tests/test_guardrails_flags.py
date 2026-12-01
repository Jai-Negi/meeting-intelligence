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

    async def fake_guard(text, client=None):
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

    _set(monkeypatch, guardrail_token_budget=12345)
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
