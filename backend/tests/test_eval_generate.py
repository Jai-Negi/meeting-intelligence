import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from evals.dataset import load_case  # noqa: E402
from evals.groq_client import JSONReply  # noqa: E402
from evals.synthetic import generate  # noqa: E402
from evals.synthetic.specs import SPECS  # noqa: E402
from evals.synthetic.verify import Verification  # noqa: E402

SPEC = next(spec for spec in SPECS if spec.id == "case_15_very_short_checkin")
LINES = ["Ben, can you upload the slides today?", "Yes, today.", "Chloe, book the room for tomorrow?", "Sure."]


class _FakeWriter:
    def __init__(self):
        self.prompts = []

    def chat_json(self, **kwargs):
        self.prompts.append(kwargs["user"])
        return JSONReply(data={"transcript_lines": LINES}, model=kwargs["model"], input_tokens=500,
                         output_tokens=700, reasoning_tokens=400)


def _verifier(*outcomes):
    """A fake verify function that returns the given (passed, failures) outcomes in turn."""
    queue = list(outcomes)
    calls = []

    def fake_verify(spec, lines, client, model):
        calls.append(model)
        passed, failures = queue.pop(0)
        return Verification(passed, failures, [], None, verifier_tokens=300)

    fake_verify.calls = calls
    return fake_verify


FIXED_TIME = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)


def test_a_case_that_passes_first_time_is_built_from_its_spec():
    writer = _FakeWriter()

    case, log = generate.generate_case(SPEC, writer, _verifier((True, [])), now=lambda: FIXED_TIME)

    assert case.source == "generated"
    assert case.planted == SPEC.planted
    assert case.transcript_lines == LINES
    assert case.generation.attempts == 1
    assert case.generation.writer_model == generate.WRITER_MODEL
    assert case.generation.verifier_model == generate.VERIFIER_MODEL
    assert log["status"] == "accepted"
    assert log["attempts"][0]["writer_tokens"] == 1200


def test_a_retry_repairs_the_last_draft_with_its_numbered_lines_and_reasons():
    writer = _FakeWriter()
    verifier = _verifier((False, ["line 2 looks like a commitment that is not in the plan"]), (True, []))

    case, log = generate.generate_case(SPEC, writer, verifier, now=lambda: FIXED_TIME)

    assert case.generation.attempts == 2
    assert "Repair it" not in writer.prompts[0]
    repair = writer.prompts[1]
    assert "Repair it" in repair
    assert "- line 2 looks like a commitment that is not in the plan" in repair
    assert "2. Yes, today." in repair
    assert "Keep every other line exactly as it is" in repair
    assert [a["mode"] for a in log["attempts"]] == ["write", "repair"]
    assert [a["passed"] for a in log["attempts"]] == [False, True]


def test_a_spec_is_discarded_after_three_failed_attempts():
    writer = _FakeWriter()
    verifier = _verifier(*[(False, ["number 15 is missing"])] * 3)

    case, log = generate.generate_case(SPEC, writer, verifier, now=lambda: FIXED_TIME)

    assert case is None
    assert log["status"] == "discarded"
    assert len(writer.prompts) == generate.MAX_ATTEMPTS == 3


def test_the_writer_prompt_contains_the_plan_and_rules():
    prompt = generate.writer_prompt(SPEC, [])

    assert "Upload the slides to the shared drive. Owner: Ben. Due: \"today\"" in prompt
    assert "Tuesday 06 October 2026" in prompt
    assert "People present: Ben, Chloe" in prompt
    assert "No speaker labels" in prompt
    assert "about 80 words" in prompt


def test_run_saves_accepted_cases_that_load_and_logs_no_transcript_text(tmp_path):
    log_path = tmp_path / "log.json"
    generate.run((SPEC,), _FakeWriter(), cases_dir=tmp_path, log_path=log_path, verify_fn=_verifier((True, [])))

    case = load_case(tmp_path / f"{SPEC.id}.json")
    assert case.has_ground_truth
    log_text = log_path.read_text()
    assert "upload the slides today" not in log_text
    log = json.loads(log_text)
    assert log["summary"]["accepted"] == 1
    assert log["summary"]["writer_tokens"] == 1200
    assert log["summary"]["verifier_tokens"] == 300


def test_run_skips_cases_that_already_exist_unless_forced(tmp_path):
    (tmp_path / f"{SPEC.id}.json").write_text("{}")
    writer = _FakeWriter()

    generate.run((SPEC,), writer, cases_dir=tmp_path, log_path=tmp_path / "log.json", verify_fn=_verifier())

    assert writer.prompts == []

    generate.run((SPEC,), writer, cases_dir=tmp_path, log_path=tmp_path / "log.json", force=True,
                 verify_fn=_verifier((True, [])))

    assert len(writer.prompts) == 1


def test_a_discarded_spec_is_logged_but_not_saved(tmp_path):
    log = generate.run((SPEC,), _FakeWriter(), cases_dir=tmp_path, log_path=tmp_path / "log.json",
                       verify_fn=_verifier(*[(False, ["too short"])] * 3))

    assert not (tmp_path / f"{SPEC.id}.json").exists()
    assert log["summary"]["discarded"] == 1
    assert log["specs"][SPEC.id]["attempts"][2]["failures"] == ["too short"]


def test_rejected_drafts_are_only_kept_when_asked(tmp_path):
    keep = tmp_path / "rejected"
    generate.generate_case(SPEC, _FakeWriter(), _verifier((False, ["too short"]), (True, [])), now=lambda: FIXED_TIME)
    assert not keep.exists()

    generate.generate_case(SPEC, _FakeWriter(), _verifier((False, ["too short"]), (True, [])), now=lambda: FIXED_TIME,
                           keep_rejected=keep)

    saved = json.loads((keep / f"{SPEC.id}_attempt_1.json").read_text())
    assert saved == {"failures": ["too short"], "transcript_lines": LINES}


def test_a_daily_limit_stops_the_run_cleanly_and_is_logged(tmp_path):
    from evals.groq_client import GroqLimitReached

    class _LimitedWriter(_FakeWriter):
        def chat_json(self, **kwargs):
            if self.prompts:
                raise GroqLimitReached("openai/gpt-oss-120b limit reached, Groq asked to wait 2400s")
            return super().chat_json(**kwargs)

    second = next(spec for spec in SPECS if spec.id == "case_16_relative_dates")
    log = generate.run((SPEC, second), _LimitedWriter(), cases_dir=tmp_path, log_path=tmp_path / "log.json",
                       verify_fn=_verifier((True, [])))

    assert (tmp_path / f"{SPEC.id}.json").exists()
    assert not (tmp_path / f"{second.id}.json").exists()
    assert log["stopped_early"]["at_spec"] == second.id
    assert "limit reached" in log["stopped_early"]["reason"]


def test_a_discarded_spec_is_not_tried_again_unless_forced(tmp_path):
    log_path = tmp_path / "log.json"
    generate.run((SPEC,), _FakeWriter(), cases_dir=tmp_path, log_path=log_path,
                 verify_fn=_verifier(*[(False, ["too short"])] * 3))
    writer = _FakeWriter()

    generate.run((SPEC,), writer, cases_dir=tmp_path, log_path=log_path, verify_fn=_verifier())
    assert writer.prompts == []

    generate.run((SPEC,), writer, cases_dir=tmp_path, log_path=log_path, force=True, verify_fn=_verifier((True, [])))
    assert len(writer.prompts) == 1


def test_a_completed_run_clears_an_earlier_stopped_note(tmp_path):
    log_path = tmp_path / "log.json"
    log_path.write_text(json.dumps({"specs": {}, "stopped_early": {"at_spec": "x", "reason": "limit"}}))

    log = generate.run((SPEC,), _FakeWriter(), cases_dir=tmp_path, log_path=log_path, verify_fn=_verifier((True, [])))

    assert "stopped_early" not in log


def test_the_writer_prompt_forbids_extra_tasks_with_examples():
    prompt = generate.writer_prompt(SPEC, [])

    assert "This is the most important rule" in prompt
    assert '"we should"' in prompt and '"let\'s"' in prompt
    assert "Wrong, because these are tasks that are not in the list" in prompt
    assert "Right, small talk that plans nothing" in prompt
    assert generate.WRITER_PROMPT_VERSION == "5"


def test_a_repair_keeps_the_plan_in_view():
    repair = generate.repair_prompt(SPEC, ["A line."], ["length is 10 words, expected 48 to 112"])

    assert "Upload the slides to the shared drive. Owner: Ben" in repair
    assert "smallest change that works" in repair
