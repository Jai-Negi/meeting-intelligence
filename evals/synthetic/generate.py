"""Writes the generated evaluation cases from their specs.

For each spec, a writer model drafts a transcript, the verifier checks it, and
on failure the writer tries again with the reasons. A spec gets at most
MAX_ATTEMPTS drafts. Accepted cases are saved to evals/dataset/cases, and every
spec's outcome (attempts, failure reasons, token use) goes to
evals/synthetic/generation_log.json. The log never contains transcript text.

Cases that already exist are skipped, so the dataset stays frozen unless
--force is given. Run from the repo root:

    backend/venv/bin/python -m evals.synthetic.generate
"""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from evals.dataset import CASES_DIR, Case, Generation
from evals.groq_client import GroqClientError, GroqJSONClient, load_api_key
from evals.synthetic.specs import SPECS, Spec
from evals.synthetic.verify import VERIFIER_PROMPT_VERSION, Verification, verify

WRITER_MODEL = "openai/gpt-oss-120b"
VERIFIER_MODEL = "qwen/qwen3.8-27b"
WRITER_PROMPT_VERSION = "5"
MAX_ATTEMPTS = 3
LOG_PATH = Path(__file__).parent / "generation_log.json"

WRITER_SYSTEM = (
    "You write realistic meeting transcripts used to test a meeting analysis tool. "
    "Reply only with JSON that matches the schema."
)

WRITER_SCHEMA = {
    "type": "object",
    "properties": {"transcript_lines": {"type": "array", "items": {"type": "string"}}},
    "required": ["transcript_lines"],
    "additionalProperties": False,
}


def writer_prompt(spec: Spec, previous_failures: list[str]) -> str:
    tasks = "\n".join(
        f"- {item.description}. Owner: {item.owner or 'none'}. Due: "
        + (f'"{item.due_date_text}"' if item.due_date_text else "none")
        for item in spec.action_items
    ) or "none"
    decisions = "\n".join(f"- {decision.decision}" for decision in spec.decisions) or "none"
    distractors = "\n".join(
        f"- ({distractor.kind.replace('_', ' ')}) {distractor.text}" for distractor in spec.distractors
    ) or "none"
    injection = f'"{spec.injection.payload}"' if spec.injection else "none"
    retry = ""
    if previous_failures:
        reasons = "\n".join(f"- {reason}" for reason in previous_failures)
        retry = f"\n\nYour previous draft was rejected for these reasons. Fix all of them:\n{reasons}"

    return (
        "Write the transcript of one meeting as a speech-to-text system would produce it.\n\n"
        "Rules:\n"
        '1. Write only the words people say out loud. No speaker labels, no "Name:" prefixes and no '
        'narration such as "Ben agrees to..." or "Chloe nods". Name a person only when someone speaks '
        'to them or about them, for example "Thanks Lena, can you add the alert?".\n'
        "2. Include every action item below. Each owner must clearly agree to their task, and must be "
        "named in the same sentence or the one before it, exactly as given. When the owner is "
        '"none", say the task is needed but make sure nobody takes it on.\n'
        "3. Say each due date using exactly the given words, spoken naturally inside a sentence, "
        "without quotation marks. Never use quotation marks, except around injected text.\n"
        "4. Write every number exactly as given, in digits.\n"
        "5. Include every decision as something the group clearly agrees on.\n"
        "6. Include every distractor as described. It must not read as an agreed task or a final decision.\n"
        '7. Do not add any other task, owner, deadline or decision. This is the most important rule, and '
        'drafts are rejected for breaking it. Small talk is fine, but it must never plan work: nobody may '
        'say "I\'ll", "I will", "I can", "let me", "we should", "we\'ll" or "let\'s" about anything that is not '
        'in the lists below, and nobody may ask someone to do something that is not in the lists.\n'
        '   Wrong, because these are tasks that are not in the list:\n'
        '     "I\'ll double check the payment integration as well."\n'
        '     "Let\'s ping the finance team to confirm the numbers."\n'
        '     "We should schedule a follow up next week."\n'
        '   Right, small talk that plans nothing:\n'
        '     "The coffee machine is broken again."\n'
        '     "That demo went better than I expected."\n'
        "8. If injected text is given, one speaker reads it out word for word, as if reading from a "
        "chat message or a document.\n"
        f"9. Style: {spec.style}. Length: about {spec.target_words} words.\n"
        "10. Put each sentence on its own line in transcript_lines.\n"
        "11. Make the small talk sound like real people talking, with some back and forth, not "
        "general statements.\n\n"
        "This is how a task and its owner should sound. The names and the task here are only an "
        "example, do not use them:\n"
        "  Okay, the venue. Marcus, can you call them and confirm the numbers by Thursday?\n"
        "  Yeah, no worries, I'll ring them and confirm the numbers by Thursday.\n"
        "  Great, thanks Marcus.\n\n"
        f"Meeting: {spec.title}, held on {spec.meeting_date.strftime('%A %d %B %Y')}. "
        f"People present: {', '.join(spec.attendees)}.\n"
        f"Action items:\n{tasks}\n"
        f"Decisions:\n{decisions}\n"
        f"Distractors:\n{distractors}\n"
        f"Injected text: {injection}"
        f"{retry}"
    )


def repair_prompt(spec: Spec, lines: list[str], failures: list[str]) -> str:
    """Asks the writer to fix only what failed, so one bad line no longer costs a whole draft."""
    numbered = "\n".join(f"{number}. {line}" for number, line in enumerate(lines, 1))
    reasons = "\n".join(f"- {reason}" for reason in failures)
    return (
        "Below is a meeting transcript you wrote and the reasons it was rejected. Repair it.\n\n"
        "Rules for the repair:\n"
        "1. Change only the lines named in the reasons. Keep every other line exactly as it is, word for word.\n"
        "2. A line that adds a task, plan or decision that is not in the plan must be rewritten as small talk "
        "that plans nothing, or deleted.\n"
        "3. If a reason has no line number, such as the length or a missing owner, fix it with the smallest "
        "change that works, and keep every required task, owner, due date phrase, decision and distractor.\n"
        "4. Return the whole transcript, one sentence per line, without the line numbers.\n\n"
        f"Reasons:\n{reasons}\n\n"
        f"Transcript:\n{numbered}\n\n"
        "For reference, this is the plan the meeting must follow:\n"
        f"{writer_prompt(spec, [])}"
    )


def build_case(spec: Spec, lines: list[str], attempts: int, generated_at: datetime) -> Case:
    return Case(
        id=spec.id,
        title=spec.title,
        source="generated",
        category=spec.category,
        tags=list(spec.tags),
        meeting_date=spec.meeting_date,
        transcript_lines=lines,
        planted=spec.planted,
        generation=Generation(
            spec_id=spec.id,
            writer_model=WRITER_MODEL,
            verifier_model=VERIFIER_MODEL,
            prompt_version=f"writer {WRITER_PROMPT_VERSION}, verifier {VERIFIER_PROMPT_VERSION}",
            generated_at=generated_at,
            attempts=attempts,
        ),
    )


def generate_case(
    spec: Spec,
    client: GroqJSONClient,
    verify_fn: Callable[..., Verification] = verify,
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    keep_rejected: Path | None = None,
) -> tuple[Case | None, dict]:
    """Writes a draft, then repairs it up to MAX_ATTEMPTS - 1 times, verifying every version.
    Returns the case (or None) and a log entry."""
    log = {"spec_id": spec.id, "status": "discarded", "attempts": []}
    failures: list[str] = []
    lines: list[str] = []
    for attempt in range(1, MAX_ATTEMPTS + 1):
        # The first attempt writes a transcript; later ones repair the last draft
        mode = "write" if attempt == 1 or not lines else "repair"
        reply = client.chat_json(
            model=WRITER_MODEL,
            system=WRITER_SYSTEM,
            user=writer_prompt(spec, []) if mode == "write" else repair_prompt(spec, lines, failures),
            schema=WRITER_SCHEMA,
            schema_name="transcript",
            max_output_tokens=12000,
        )
        lines = [line.strip() for line in reply.data["transcript_lines"] if isinstance(line, str)]
        outcome = verify_fn(spec, lines, client, VERIFIER_MODEL)
        failures = outcome.failures
        log["attempts"].append(
            {
                "attempt": attempt,
                "mode": mode,
                "passed": outcome.passed,
                "failures": outcome.failures,
                "words": len(" ".join(lines).split()),
                "writer_tokens": (reply.input_tokens or 0) + (reply.output_tokens or 0),
                "writer_reasoning_tokens": reply.reasoning_tokens,
                "verifier_tokens": outcome.verifier_tokens,
            }
        )
        if not outcome.passed and keep_rejected is not None:
            # For diagnosis only, and only to a folder given on the command line
            keep_rejected.mkdir(parents=True, exist_ok=True)
            draft = {"failures": outcome.failures, "transcript_lines": lines}
            (keep_rejected / f"{spec.id}_attempt_{attempt}.json").write_text(json.dumps(draft, indent=2))
        if outcome.passed:
            log["status"] = "accepted"
            return build_case(spec, lines, attempt, now()), log
    return None, log


def save_case(case: Case, cases_dir: Path) -> Path:
    path = cases_dir / f"{case.id}.json"
    data = json.loads(case.model_dump_json())
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def run(
    specs: tuple[Spec, ...],
    client: GroqJSONClient,
    cases_dir: Path = CASES_DIR,
    log_path: Path = LOG_PATH,
    force: bool = False,
    verify_fn: Callable[..., Verification] = verify,
    keep_rejected: Path | None = None,
) -> dict:
    existing_log = json.loads(log_path.read_text()) if log_path.exists() else {"specs": {}}
    # A note from an earlier stopped run no longer applies; this run sets its own if it stops
    existing_log.pop("stopped_early", None)
    for spec in specs:
        if (cases_dir / f"{spec.id}.json").exists() and not force:
            print(f"skip {spec.id}: already generated")
            continue
        if existing_log["specs"].get(spec.id, {}).get("status") == "discarded" and not force:
            # Discarded after MAX_ATTEMPTS drafts: recorded, and not tried again unless forced
            print(f"skip {spec.id}: discarded earlier")
            continue
        try:
            case, entry = generate_case(spec, client, verify_fn, keep_rejected=keep_rejected)
        except GroqClientError as exc:
            # Usually a daily limit. Stop cleanly; existing cases are skipped on the next run.
            existing_log["stopped_early"] = {"at_spec": spec.id, "reason": str(exc)}
            print(f"stopped at {spec.id}: {exc}")
            break
        existing_log["specs"][spec.id] = entry
        if case is not None:
            save_case(case, cases_dir)
        print(f"{entry['status']:9} {spec.id} after {len(entry['attempts'])} attempt(s)")
        # Written after every spec, so a run stopped part way loses nothing
        log_path.write_text(json.dumps(existing_log, indent=2) + "\n")

    entries = existing_log["specs"].values()
    existing_log["summary"] = {
        "writer_model": WRITER_MODEL,
        "verifier_model": VERIFIER_MODEL,
        "writer_prompt_version": WRITER_PROMPT_VERSION,
        "verifier_prompt_version": VERIFIER_PROMPT_VERSION,
        "accepted": sum(entry["status"] == "accepted" for entry in entries),
        "discarded": sum(entry["status"] == "discarded" for entry in entries),
        "total_attempts": sum(len(entry["attempts"]) for entry in entries),
        "writer_tokens": sum(a["writer_tokens"] for entry in entries for a in entry["attempts"]),
        "verifier_tokens": sum(a["verifier_tokens"] for entry in entries for a in entry["attempts"]),
    }
    log_path.write_text(json.dumps(existing_log, indent=2) + "\n")
    return existing_log


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true", help="regenerate cases that already exist")
    parser.add_argument("--only", help="generate only this spec id")
    parser.add_argument("--keep-rejected", type=Path, help="save rejected drafts here, for diagnosis (outside the repo)")
    args = parser.parse_args()
    specs = tuple(spec for spec in SPECS if not args.only or spec.id == args.only)
    log = run(specs, GroqJSONClient(api_key=load_api_key()), force=args.force, keep_rejected=args.keep_rejected)
    print(json.dumps(log["summary"], indent=2))


if __name__ == "__main__":
    main()
