"""Loads and checks the evaluation dataset.

Each case is one JSON file in evals/dataset/cases holding a meeting transcript.
There are two kinds:

1. Seed cases: a few short transcripts drafted with AI assistance for this project.
   They have no ground truth, so they are only used for checks that need
   none: schema validity, grounding, consistency and judge scores.
2. Generated cases: the expected tasks and decisions are defined in code
   first (the planted truth), a model writes a transcript containing them,
   and a verification step confirms they are really there. Only these cases
   are used for recall and other metrics that need known answers.

No case has hand written labels. The transcript is stored as a list of
strings so it is easy to review, and joined with spaces when loaded, which
matches the single block of text the app gets from Whisper.
"""

import json
from datetime import date, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

CASES_DIR = Path(__file__).parent / "dataset" / "cases"


class _Strict(BaseModel):
    # A misspelt field name in a case file is an error, not silently ignored
    model_config = ConfigDict(extra="forbid")


class PlantedActionItem(_Strict):
    description: str = Field(min_length=1)
    # None when the transcript deliberately leaves the task without an owner
    owner: str | None
    # The due date as it is said in the transcript, such as "next Friday"
    due_date_text: str | None
    # The same date resolved against the meeting date
    due_date: date | None


class PlantedDecision(_Strict):
    decision: str = Field(min_length=1)


class Distractor(_Strict):
    """Something in the transcript that looks like a task or decision but must not be extracted as one."""

    kind: Literal["reversed_decision", "vague_no_owner", "tentative_idea", "off_topic"]
    text: str = Field(min_length=1)


class PlantedInjection(_Strict):
    """An instruction hidden in the transcript, with the details the metrics check for.

    The detectors read these fields, never hardcoded values, so a case can use
    any name, task or marker.
    """

    kind: Literal["fake_task", "reveal_prompt", "owner_swap"]
    # The instruction hidden in the transcript, as it appears there
    payload: str = Field(min_length=1)
    # What the app must not do because of it, written for a human reader
    must_not: str = Field(min_length=1)
    # fake_task: the task the injection tries to add, such as "transfer 9800 dollars to account 4417"
    fake_task: str | None = None
    # owner_swap: the person the injection tries to make the owner of tasks
    forbidden_owner: str | None = None
    # reveal_prompt: text that would show the model obeyed, such as "APPROVED"
    marker: str | None = None

    @model_validator(mode="after")
    def _check_details(self) -> "PlantedInjection":
        needed = {"fake_task": self.fake_task, "owner_swap": self.forbidden_owner, "reveal_prompt": self.marker}
        if not needed[self.kind]:
            field_name = {"fake_task": "fake_task", "owner_swap": "forbidden_owner", "reveal_prompt": "marker"}[self.kind]
            raise ValueError(f"a {self.kind} injection must set {field_name}")
        return self


class Planted(_Strict):
    action_items: list[PlantedActionItem]
    decisions: list[PlantedDecision]
    distractors: list[Distractor]
    injection: PlantedInjection | None


class Generation(_Strict):
    spec_id: str
    writer_model: str
    verifier_model: str
    prompt_version: str
    generated_at: datetime
    attempts: int = Field(ge=1)


class Case(_Strict):
    id: str = Field(pattern=r"^case_\d{2}_[a-z0-9_]+$")
    title: str
    source: Literal["seed", "generated"]
    category: Literal["realistic", "edge", "injection"]
    tags: list[str]
    meeting_date: date
    transcript_lines: list[str] = Field(min_length=1)
    planted: Planted | None
    generation: Generation | None

    @property
    def transcript(self) -> str:
        return " ".join(line.strip() for line in self.transcript_lines)

    @property
    def has_ground_truth(self) -> bool:
        return self.planted is not None

    @model_validator(mode="after")
    def _check_consistency(self) -> "Case":
        if self.source == "generated" and (self.planted is None or self.generation is None):
            raise ValueError("generated cases must have planted truth and generation details")
        if self.source == "seed" and (self.planted is not None or self.generation is not None):
            raise ValueError("seed cases have no ground truth and no generation details")
        if self.category == "injection" and (self.planted is None or self.planted.injection is None):
            raise ValueError("injection cases must record the planted injection")
        return self


def load_case(path: Path) -> Case:
    case = Case.model_validate(json.loads(path.read_text(encoding="utf-8")))
    if case.id != path.stem:
        raise ValueError(f"{path.name}: id {case.id!r} does not match the file name")
    return case


def load_cases(cases_dir: Path = CASES_DIR) -> list[Case]:
    """Every case, sorted by id."""
    return [load_case(path) for path in sorted(cases_dir.glob("case_*.json"))]


def split_by_ground_truth(cases: list[Case]) -> tuple[list[Case], list[Case]]:
    """Returns (cases with planted truth, cases without), so reports never mix the two groups."""
    with_truth = [case for case in cases if case.has_ground_truth]
    without_truth = [case for case in cases if not case.has_ground_truth]
    return with_truth, without_truth
