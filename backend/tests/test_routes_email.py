import asyncio
import json
from types import SimpleNamespace

import pytest

from app.agents import email_agent
from app.api import routes_email, routes_meetings
from app.database.models import ActionItem, Decision, Meeting, Transcript
from app.database.session import SessionLocal


def _seed_meeting(
    status: str = "completed", with_transcript: bool = True, job_id: str = "job-1", error: str | None = None
) -> str:
    db = SessionLocal()
    try:
        db.add(Meeting(id=job_id, filename="standup.mp3", file_path="x", status=status, error=error))
        db.flush()
        if with_transcript:
            db.add(Transcript(meeting_id=job_id, text="We agreed to ship on Friday.", language="en"))
            db.add(ActionItem(meeting_id=job_id, description="Send the deck", owner="Sam", due_date="Friday"))
            db.add(Decision(meeting_id=job_id, decision="Ship on Friday", context="the team agreed"))
        db.commit()
    finally:
        db.close()
    return job_id


def _fake_email_agent(result, calls):
    class _Agent:
        async def execute(self, **kwargs):
            calls.append(kwargs)
            return result

    return _Agent


def test_completed_meeting_gets_a_drafted_email(client, monkeypatch):
    job_id = _seed_meeting()
    calls = []
    draft = SimpleNamespace(subject="Follow up: launch", body="Hi all,\n\nWe ship Friday.")
    monkeypatch.setattr(
        routes_email, "EmailAgent", _fake_email_agent(SimpleNamespace(success=True, data=draft), calls)
    )

    response = client.post(f"/meetings/{job_id}/email")

    assert response.status_code == 200
    assert response.json() == {"subject": "Follow up: launch", "body": "Hi all,\n\nWe ship Friday."}
    assert calls == [
        {
            "transcript_text": "We agreed to ship on Friday.",
            "action_items": [{"description": "Send the deck", "owner": "Sam", "due_date": "Friday"}],
            "decisions": [{"decision": "Ship on Friday", "context": "the team agreed"}],
            "unavailable": [],
        }
    ]


def test_real_agent_is_wired_through_to_the_language_model(client, monkeypatch):
    job_id = _seed_meeting()
    prompts = []

    async def fake_llm(prompt, system=None, **kwargs):
        prompts.append(prompt)
        return json.dumps({"subject": "Follow up", "body": "Hi all,\n\n[Your name]"})

    monkeypatch.setattr(email_agent, "generate_completion", fake_llm)

    response = client.post(f"/meetings/{job_id}/email")

    assert response.status_code == 200
    assert response.json()["subject"] == "Follow up"
    assert "Send the deck (Sam, Friday)" in prompts[0]
    assert "Ship on Friday" in prompts[0]


def test_unknown_job_returns_404_without_calling_the_agent(client, monkeypatch):
    calls = []
    monkeypatch.setattr(routes_email, "EmailAgent", _fake_email_agent(None, calls))

    assert client.post("/meetings/does-not-exist/email").status_code == 404
    assert calls == []


def test_unfinished_or_failed_meetings_are_refused_without_calling_the_agent(client, monkeypatch):
    calls = []
    monkeypatch.setattr(routes_email, "EmailAgent", _fake_email_agent(None, calls))
    # a meeting that is still being analysed already has its transcript saved,
    # so the status alone has to be what stops a half finished draft
    _seed_meeting(status="processing", with_transcript=True, job_id="busy")
    _seed_meeting(status="failed", with_transcript=True, job_id="broken")

    for job_id in ("busy", "broken"):
        response = client.post(f"/meetings/{job_id}/email")
        assert response.status_code == 409
        assert "not finished processing" in response.json()["detail"]
    assert calls == []


def test_completed_meeting_without_a_transcript_is_refused(client, monkeypatch):
    calls = []
    monkeypatch.setattr(routes_email, "EmailAgent", _fake_email_agent(None, calls))
    job_id = _seed_meeting(status="completed", with_transcript=False)

    assert client.post(f"/meetings/{job_id}/email").status_code == 409
    assert calls == []


def test_agent_failure_becomes_a_502_with_the_reason(client, monkeypatch):
    job_id = _seed_meeting()
    failed = SimpleNamespace(success=False, data=None, error="the model did not return valid JSON")
    monkeypatch.setattr(routes_email, "EmailAgent", _fake_email_agent(failed, []))

    response = client.post(f"/meetings/{job_id}/email")

    assert response.status_code == 502
    assert "could not draft the email" in response.json()["detail"]
    assert "did not return valid JSON" in response.json()["detail"]


# partly failed meetings

ACTION_ITEMS_FAILED = "action items could not be extracted: action_item_agent timed out"
DECISIONS_FAILED = "decisions could not be extracted: the model did not return valid JSON"
TIMELINE_FAILED = "timeline could not be extracted: groq call failed"


@pytest.mark.parametrize(
    "error, unavailable",
    [
        (None, []),
        (ACTION_ITEMS_FAILED, ["action items"]),
        (DECISIONS_FAILED, ["decisions"]),
        (f"{DECISIONS_FAILED}; {ACTION_ITEMS_FAILED}", ["action items", "decisions"]),
        (TIMELINE_FAILED, []),
        (f"{TIMELINE_FAILED}; {DECISIONS_FAILED}", ["decisions"]),
        # a reason that quotes the wording is not a failed step of its own
        ("summary could not be extracted: decisions could not be extracted: odd reply", []),
    ],
)
def test_the_failed_steps_of_a_partly_failed_meeting_reach_the_agent(client, monkeypatch, error, unavailable):
    job_id = _seed_meeting(error=error)
    calls = []
    draft = SimpleNamespace(subject="Follow up", body="Hi all,")
    monkeypatch.setattr(
        routes_email, "EmailAgent", _fake_email_agent(SimpleNamespace(success=True, data=draft), calls)
    )

    assert client.post(f"/meetings/{job_id}/email").status_code == 200
    assert calls[0]["unavailable"] == unavailable


def test_a_meeting_whose_action_items_failed_never_tells_the_model_there_were_none(client, monkeypatch):
    job_id = _seed_meeting(error=ACTION_ITEMS_FAILED)
    db = SessionLocal()
    try:
        # A failed step saves no rows, so the meeting has decisions but no action items
        db.query(ActionItem).filter_by(meeting_id=job_id).delete()
        db.commit()
    finally:
        db.close()
    prompts = []

    async def fake_llm(prompt, system=None, **kwargs):
        prompts.append(prompt)
        return json.dumps({"subject": "Follow up", "body": "Hi all,\n\n[Your name]"})

    monkeypatch.setattr(email_agent, "generate_completion", fake_llm)

    assert client.post(f"/meetings/{job_id}/email").status_code == 200
    assert "Action items:\nNot available: the action items could not be extracted" in prompts[0]
    assert "Action items:\nNone recorded." not in prompts[0]
    assert "- Ship on Friday (the team agreed)" in prompts[0]


@pytest.mark.parametrize(
    "failing, unavailable",
    [
        ({"ActionItemAgent"}, ["action items"]),
        ({"DecisionAgent"}, ["decisions"]),
        ({"ActionItemAgent", "DecisionAgent", "TimelineAgent"}, ["action items", "decisions"]),
        ({"TimelineAgent", "SummaryAgent"}, []),
    ],
)
def test_the_failed_steps_the_pipeline_records_are_the_ones_the_email_is_told_about(
    client, monkeypatch, failing, unavailable
):
    # Runs the real pipeline writer, so a change to its wording breaks this test
    # instead of quietly sending "None recorded." for a failed step again
    job_id = _seed_meeting(status="processing")
    summary = SimpleNamespace(overview="The team agreed to ship.", key_points=["Ship"])
    results = {"ActionItemAgent": [], "TimelineAgent": [], "DecisionAgent": [], "SummaryAgent": summary}
    for name, data in results.items():
        result = (
            SimpleNamespace(success=False, data=None, error="the model timed out")
            if name in failing
            else SimpleNamespace(success=True, data=data, error=None)
        )
        monkeypatch.setattr(routes_meetings, name, _fake_email_agent(result, []))
    asyncio.run(routes_meetings._process_extractions(job_id, "We agreed to ship on Friday."))

    calls = []
    draft = SimpleNamespace(subject="Follow up", body="Hi all,")
    monkeypatch.setattr(
        routes_email, "EmailAgent", _fake_email_agent(SimpleNamespace(success=True, data=draft), calls)
    )

    assert client.post(f"/meetings/{job_id}/email").status_code == 200
    assert calls[0]["unavailable"] == unavailable


def test_a_provider_failure_gives_a_502_with_a_plain_reason_and_no_provider_detail(client, monkeypatch):
    import httpx

    from app.config import get_settings
    from app.tools import llm_tool

    settings = get_settings()
    for key, value in {"llm_provider": "groq", "groq_api_key": "k", "llm_fallback_providers": ""}.items():
        monkeypatch.setattr(settings, key, value)
    real_client = httpx.AsyncClient

    def handler(request):
        return httpx.Response(500, content='{"error": {"message": "model gpt-oss-20b crashed on node 7"}}')

    monkeypatch.setattr(llm_tool.httpx, "AsyncClient",
                        lambda **kwargs: real_client(transport=httpx.MockTransport(handler), **kwargs))
    monkeypatch.setattr(email_agent.EmailAgent, "retry_backoff_seconds", 0)
    job_id = _seed_meeting()

    response = client.post(f"/meetings/{job_id}/email")

    assert response.status_code == 502
    assert response.json()["detail"] == "could not draft the email: the AI service could not be reached"
