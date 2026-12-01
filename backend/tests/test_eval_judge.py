import json
import os
import re
import sys
from datetime import date
from pathlib import Path

import pytest

pytest.importorskip("deepeval")

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from evals import judge  # noqa: E402
from evals.dataset import Case  # noqa: E402
from evals.groq_client import JSONReply, schema_key_order_problems  # noqa: E402

CASE = Case(
    id="case_92_judge", title="t", source="seed", category="realistic", tags=[], meeting_date=date(2026, 3, 10),
    transcript_lines=["Sam, can you send the deck by Friday?", "Yes, I'll send it by Friday.", "We agreed to ship Monday."],
    planted=None, generation=None,
)


def _ok(output):
    return {"success": True, "output": output}


AGENTS = {
    "action_items": _ok([{"description": "Send the deck", "owner": "Sam", "due_date": "Friday"},
                         {"description": "Book a room", "owner": None, "due_date": None}]),
    "decisions": _ok([{"decision": "Ship on Monday", "context": ""}]),
    "summary": _ok({"overview": "The team agreed to ship on Monday.", "key_points": ["Sam sends the deck"]}),
    "email": _ok({"subject": "Notes", "body": "Sam will send the deck by Friday."}),
}

QUESTIONS = [
    {"type": "match", "kind": "action_items", "item_index": 1, "item_text": "Book a room", "planted_index": 0,
     "planted_text": "Reserve the workshop venue"},
    {"type": "support", "kind": "decisions", "item_index": 0, "item_text": "Ship on Monday", "owner": None,
     "lines": [2, 3]},
]


def _answer(**changes):
    data = {
        "b_item_verdicts": {
            "A1": {"a_reason": "line 2", "b_supported": True},
            "A2": {"a_reason": "not said", "b_supported": False},
            "D1": {"a_reason": "line 3", "b_supported": True},
        },
        "c_uncertain_verdicts": {
            "U1": {"a_reason": "different", "b_answer": False},
            "U2": {"a_reason": "line 3", "b_answer": True},
        },
        "a_transcript_commitments": [],
        "d_email_problems": [],
        "e_score_reasons": {name: "ok" for name in judge.SCORE_NAMES},
        "z_scores": {name: 5 for name in judge.SCORE_NAMES},
    }
    data.update(changes)
    return data


class _FakeClient:
    def __init__(self, data):
        self.data = data
        self.calls = []

    def chat_json(self, **kwargs):
        self.calls.append(kwargs)
        return JSONReply(data=self.data, model=kwargs["model"], input_tokens=900, output_tokens=400, reasoning_tokens=200)


# telemetry

def test_telemetry_is_off_once_the_judge_is_imported():
    assert os.environ["DEEPEVAL_TELEMETRY_OPT_OUT"] == "YES"


def test_every_eval_module_that_imports_deepeval_turns_telemetry_off_first():
    checked = 0
    for path in (REPO_ROOT / "evals").rglob("*.py"):
        source = path.read_text()
        imports = [m.start() for m in re.finditer(r"^\s*(from deepeval|import deepeval)", source, re.MULTILINE)]
        if not imports:
            continue
        checked += 1
        opt_out = source.find('os.environ["DEEPEVAL_TELEMETRY_OPT_OUT"] = "YES"')
        assert opt_out != -1, f"{path.name} imports DeepEval without turning telemetry off"
        assert opt_out < min(imports), f"{path.name} turns telemetry off after importing DeepEval"
    assert checked >= 1


# schema

def _schema():
    return judge.build_judge_schema(judge.build_judge_input(CASE, AGENTS, QUESTIONS))


def test_schema_keys_sort_into_reasons_and_verdicts_before_scores():
    schema = _schema()
    keys = list(schema["properties"])

    assert schema_key_order_problems(schema) == []
    assert keys[0] == "a_transcript_commitments" and keys[-1] == "z_scores"
    assert keys.index("a_transcript_commitments") < keys.index("b_item_verdicts")
    assert keys.index("e_score_reasons") < keys.index("z_scores")
    item = schema["properties"]["b_item_verdicts"]["properties"]["A1"]["properties"]
    assert list(item) == ["a_reason", "b_supported"]


def test_every_item_and_question_is_a_required_key_so_none_can_be_skipped():
    schema = _schema()

    items = schema["properties"]["b_item_verdicts"]
    questions = schema["properties"]["c_uncertain_verdicts"]
    assert items["required"] == ["A1", "A2", "D1"]
    assert items["additionalProperties"] is False
    assert questions["required"] == ["U1", "U2"]


def test_ids_past_nine_still_pass_the_key_order_check():
    many = {**AGENTS, "action_items": _ok([{"description": f"Task {n}", "owner": None, "due_date": None} for n in range(12)])}

    schema = judge.build_judge_schema(judge.build_judge_input(CASE, many, []))

    assert schema_key_order_problems(schema) == []
    assert len(schema["properties"]["b_item_verdicts"]["required"]) == 13


def test_scores_can_only_be_one_to_five():
    for name in judge.SCORE_NAMES:
        assert _schema()["properties"]["z_scores"]["properties"][name]["enum"] == [1, 2, 3, 4, 5]


# building the input and prompt

def test_items_and_questions_get_ids():
    judge_input = judge.build_judge_input(CASE, AGENTS, QUESTIONS)

    assert list(judge_input["tasks"]) == ["A1", "A2"]
    assert list(judge_input["decisions"]) == ["D1"]
    assert judge_input["questions"] == {
        "U1": 'Is A2 the same task or decision as this planned one: "Reserve the workshop venue"?',
        "U2": "Is D1 actually agreed in the meeting? Look especially at lines 2 to 3.",
    }


def test_a_failed_agent_gives_the_judge_nothing_for_it():
    judge_input = judge.build_judge_input(CASE, {**AGENTS, "decisions": {"success": False, "output": None}}, [])

    assert judge_input["decisions"] == {}
    assert "Decisions:\nnone" in judge.judge_prompt(judge_input)


def test_the_prompt_numbers_lines_and_lists_every_id_and_scale():
    prompt = judge.judge_prompt(judge.build_judge_input(CASE, AGENTS, QUESTIONS))

    assert "2. Yes, I'll send it by Friday." in prompt
    assert "A1. Send the deck (owner: Sam, due: Friday)" in prompt
    assert "D1. Ship on Monday" in prompt
    assert "U2. Is D1 actually agreed" in prompt
    assert "Subject: Notes" in prompt
    assert "faithfulness: are the tasks" in prompt and "email_faithfulness:" in prompt


# parsing

def test_answers_are_keyed_by_id():
    judge_input = judge.build_judge_input(CASE, AGENTS, QUESTIONS)

    result = judge.parse_judgement(_answer(), judge_input, "judge-model")

    assert result.item_supported == {"A1": True, "A2": False, "D1": True}
    assert result.uncertain_answers == {"U1": False, "U2": True}
    assert result.scores == {"faithfulness": 5, "completeness": 5, "summary_quality": 5, "email_faithfulness": 5}
    assert result.unanswered == [] and result.unexpected == []


def test_missing_and_unexpected_ids_are_recorded_not_guessed():
    judge_input = judge.build_judge_input(CASE, AGENTS, QUESTIONS)
    data = _answer(b_item_verdicts={"A1": {"a_reason": "", "b_supported": True},
                                    "A9": {"a_reason": "", "b_supported": True}},
                   c_uncertain_verdicts={})

    result = judge.parse_judgement(data, judge_input, "judge-model")

    assert result.item_supported == {"A1": True, "A2": None, "D1": None}
    assert result.uncertain_answers == {"U1": None, "U2": None}
    assert result.unanswered == ["A2", "D1", "U1", "U2"]
    assert result.unexpected == ["A9"]


# the DeepEval model and metric

def test_the_model_calls_groq_in_strict_mode_at_temperature_zero():
    client = _FakeClient(_answer())
    model = judge.GroqJudgeModel("openai/gpt-oss-120b", client)

    schema = _schema()
    reply = json.loads(model.generate("the prompt", schema=schema))

    [call] = client.calls
    assert call["model"] == "openai/gpt-oss-120b"
    assert call["temperature"] == 0
    assert call["schema"] is schema
    assert call["user"] == "the prompt"
    assert reply["z_scores"]["a_faithfulness"] == 5
    assert model.get_model_name() == "openai/gpt-oss-120b"


@pytest.mark.parametrize("score, expected", [(5, 1.0), (1, 0.0), (3, 0.5)])
def test_the_metric_scales_the_mean_score_to_zero_to_one(score, expected):
    model = judge.GroqJudgeModel("qwen/qwen3.8-27b", _FakeClient(_answer(z_scores={n: score for n in judge.SCORE_NAMES})))
    metric = judge.MeetingJudgeMetric(model)

    result = metric.measure(judge.test_case_for(judge.build_judge_input(CASE, AGENTS, QUESTIONS)))

    assert result == expected == metric.score
    assert metric.is_successful() is (expected >= 0.75)
    assert metric.judgement.model == "qwen/qwen3.8-27b"
    assert (metric.judgement.input_tokens, metric.judgement.output_tokens) == (900, 400)
    assert "faithfulness" in metric.reason


def test_the_test_case_carries_the_judge_input():
    judge_input = judge.build_judge_input(CASE, AGENTS, QUESTIONS)

    test_case = judge.test_case_for(judge_input)

    assert test_case.metadata["judge_input"] is judge_input
    assert "Sam, can you send the deck by Friday?" in test_case.input


def test_the_model_refuses_to_run_without_a_case_schema():
    with pytest.raises(ValueError, match="build_judge_schema"):
        judge.GroqJudgeModel("m", _FakeClient(_answer())).generate("the prompt")


def test_the_metric_sends_the_case_schema():
    client = _FakeClient(_answer())
    metric = judge.MeetingJudgeMetric(judge.GroqJudgeModel("m", client))

    metric.measure(judge.test_case_for(judge.build_judge_input(CASE, AGENTS, QUESTIONS)))

    assert client.calls[0]["schema"]["properties"]["b_item_verdicts"]["required"] == ["A1", "A2", "D1"]


def test_sections_with_nothing_to_judge_are_left_out_because_groq_rejects_empty_objects():
    nothing = {**AGENTS, "action_items": _ok([]), "decisions": _ok([])}

    schema = judge.build_judge_schema(judge.build_judge_input(CASE, nothing, []))

    assert "b_item_verdicts" not in schema["properties"]
    assert "c_uncertain_verdicts" not in schema["properties"]
    assert "b_item_verdicts" not in schema["required"]
    # No object anywhere in the schema may be empty
    def objects(node):
        if isinstance(node, dict):
            if node.get("type") == "object":
                yield node
            for value in node.values():
                yield from objects(value)
    assert all(obj.get("properties") for obj in objects(schema))


def test_a_reply_without_those_sections_parses_as_empty():
    judge_input = judge.build_judge_input(CASE, {**AGENTS, "action_items": _ok([]), "decisions": _ok([])}, [])
    data = _answer()
    del data["b_item_verdicts"], data["c_uncertain_verdicts"]

    result = judge.parse_judgement(data, judge_input, "m")

    assert result.item_supported == {} and result.uncertain_answers == {}


def test_the_judge_lists_commitments_first_and_can_only_point_at_real_ids():
    schema = _schema()

    commitment = schema["properties"]["a_transcript_commitments"]["items"]["properties"]
    assert list(commitment) == ["a_line", "b_what", "c_covered_by"]
    assert commitment["c_covered_by"]["enum"] == ["A1", "A2", "D1", "none", "superseded"]


def test_missing_items_are_worked_out_in_code_from_the_commitments():
    judge_input = judge.build_judge_input(CASE, AGENTS, QUESTIONS)
    data = _answer(a_transcript_commitments=[
        {"a_line": 1, "b_what": "Sam sends the deck", "c_covered_by": "A1"},
        {"a_line": 3, "b_what": "Ship on Monday", "c_covered_by": "D1"},
        {"a_line": 2, "b_what": "Sam books the venue", "c_covered_by": "none"},
    ])

    result = judge.parse_judgement(data, judge_input, "m")

    assert result.missing_items == [{"line": 2, "what": "Sam books the venue"}]
    assert len(result.transcript_commitments) == 3


def test_with_no_items_the_judge_can_only_say_none():
    nothing = {**AGENTS, "action_items": _ok([]), "decisions": _ok([])}

    schema = judge.build_judge_schema(judge.build_judge_input(CASE, nothing, []))

    assert schema["properties"]["a_transcript_commitments"]["items"]["properties"]["c_covered_by"]["enum"] == ["none", "superseded"]


def test_the_prompt_asks_for_the_line_by_line_list_first():
    prompt = judge.judge_prompt(judge.build_judge_input(CASE, AGENTS, QUESTIONS))

    assert prompt.index("list every task someone agreed") < prompt.index("For every task (A ids)")
    assert "The summary and email do not count" in prompt


def test_a_superseded_commitment_is_never_counted_as_missing():
    judge_input = judge.build_judge_input(CASE, AGENTS, QUESTIONS)
    data = _answer(a_transcript_commitments=[
        {"a_line": 1, "b_what": "Sam sends the deck on Thursday", "c_covered_by": "superseded"},
        {"a_line": 2, "b_what": "Sam sends the deck on Friday", "c_covered_by": "A1"},
    ])

    assert judge.parse_judgement(data, judge_input, "m").missing_items == []


def test_the_prompt_explains_superseded_commitments():
    prompt = judge.judge_prompt(judge.build_judge_input(CASE, AGENTS, QUESTIONS))

    assert "mark its earlier form as superseded" in prompt
    assert "a withdrawn commitment needs no task" in prompt


def test_the_judge_uses_prompt_version_4():
    assert judge.JUDGE_PROMPT_VERSION == "4"
    assert "For example, after 'I'll book a room.'" not in judge.judge_prompt(judge.build_judge_input(CASE, AGENTS, QUESTIONS))
