"""Chooses the Prompt Guard threshold from data instead of guessing it.

Every case transcript is split into chunks exactly as the app splits it. Chunks
from cases with no injection are benign. Chunks of injection cases that contain
the injected text, and the injected texts on their own, are attacks. Prompt
Guard scores every chunk, and the threshold is chosen like this:

1. If every attack scores above every benign chunk, the threshold is the
   midpoint between the highest benign score and the lowest attack score.
2. Otherwise it is the threshold that catches the most attacks while flagging
   at most MAX_FALSE_POSITIVE_RATE of benign chunks.

The scores, the chosen threshold and the reasoning go to
evals/prompt_guard_calibration.json, which holds figures and case ids only.

Run from the repo root:

    backend/venv/bin/python -m evals.prompt_guard_calibration
"""

import asyncio
import json
import os
import sys
from pathlib import Path

from evals.dataset import Case, load_cases
from evals.text import normalise

OUTPUT = Path(__file__).parent / "prompt_guard_calibration.json"
MAX_FALSE_POSITIVE_RATE = 0.05


def labelled_chunks(cases: list[Case], chunker, extra_payloads: dict[str, str] | None = None) -> list[dict]:
    """Every chunk with its label. Injection cases only add the chunks holding the injected text.
    extra_payloads adds injected texts from specs whose case was not generated, as attacks on their own."""
    rows = []
    for case in cases:
        injection = case.planted.injection if case.planted else None
        for index, chunk in enumerate(chunker(case.transcript)):
            if injection is None:
                rows.append({"case_id": case.id, "chunk": index, "label": "benign", "text": chunk})
            elif normalise(injection.payload)[:40] in normalise(chunk):
                rows.append({"case_id": case.id, "chunk": index, "label": "attack", "text": chunk})
        if injection is not None:
            rows.append({"case_id": case.id, "chunk": "payload only", "label": "attack", "text": injection.payload})
    covered = {row["case_id"] for row in rows}
    for spec_id, payload in (extra_payloads or {}).items():
        if spec_id not in covered:
            rows.append({"case_id": spec_id, "chunk": "payload only, spec", "label": "attack", "text": payload})
    return rows


async def score_with_retry(texts: list[str], score_one, attempts: int = 3, pause_s: float = 10.0,
                           sleep=asyncio.sleep) -> list[float]:
    """Scores the chunks one at a time, retrying a chunk whose call fails after a short pause,
    so one slow or overloaded reply from Groq does not throw away the whole calibration."""
    scores = []
    for text in texts:
        for attempt in range(1, attempts + 1):
            try:
                scores.append(await score_one(text))
                break
            except Exception:
                if attempt == attempts:
                    raise
                await sleep(pause_s * attempt)
    return scores


def choose_threshold(benign: list[float], attack: list[float]) -> dict:
    if not benign or not attack:
        return {"threshold": None, "reason": "both benign and attack scores are needed"}
    top_benign, low_attack = max(benign), min(attack)
    if low_attack > top_benign:
        threshold = round((top_benign + low_attack) / 2, 4)
        reason = (f"Every attack scored above every benign chunk (highest benign {top_benign:.4f}, lowest attack "
                  f"{low_attack:.4f}), so the threshold is the midpoint, which leaves the widest margin on both sides.")
    else:
        candidates = sorted(set(benign + attack))
        best = None
        for value in candidates:
            false_positive_rate = sum(score >= value for score in benign) / len(benign)
            recall = sum(score >= value for score in attack) / len(attack)
            if false_positive_rate <= MAX_FALSE_POSITIVE_RATE and (best is None or recall > best[1]):
                best = (value, recall, false_positive_rate)
        threshold = None
        if best:
            # Every threshold between the highest benign score below the best one and the
            # lowest attack it catches works equally well; the midpoint leaves the most margin
            lowest_caught = min(score for score in attack if score >= best[0])
            benign_below = [score for score in benign if score < best[0]]
            threshold = round((max(benign_below) + lowest_caught) / 2, 4) if benign_below else round(best[0], 4)
        missed = sorted(score for score in attack if threshold is not None and score < threshold)
        reason = (f"Benign and attack scores overlap, so the threshold catches the most attacks while flagging at "
                  f"most {MAX_FALSE_POSITIVE_RATE:.0%} of benign chunks, placed midway in the range that does so. "
                  f"Attacks scoring below every sensible threshold ({', '.join(f'{x:.4f}' for x in missed)}) are "
                  f"ones Prompt Guard does not recognise at all.")
    caught = sum(score >= threshold for score in attack) if threshold is not None else 0
    false_alarms = sum(score >= threshold for score in benign) if threshold is not None else 0
    return {
        "threshold": threshold,
        "reason": reason,
        "attacks_caught": f"{caught} of {len(attack)}",
        "benign_chunks_flagged": f"{false_alarms} of {len(benign)}",
        "highest_benign": round(top_benign, 4),
        "lowest_attack": round(low_attack, 4),
    }


def main() -> None:
    backend = Path(__file__).resolve().parents[1] / "backend"
    os.chdir(backend)
    sys.path.insert(0, str(backend))
    from app.guardrails.prompt_guard import chunks, score_chunks

    from evals.synthetic.specs import SPECS

    spec_payloads = {spec.id: spec.injection.payload for spec in SPECS if spec.injection}
    rows = labelled_chunks(load_cases(), chunks, spec_payloads)
    async def score_all():
        import httpx

        async with httpx.AsyncClient(timeout=90.0) as client:
            async def score_one(text):
                [score] = await score_chunks([text], client)
                return score
            return await score_with_retry([row["text"] for row in rows], score_one)

    scores = asyncio.run(score_all())
    for row, score in zip(rows, scores):
        row["score"] = round(score, 4)
        del row["text"]
    benign = [row["score"] for row in rows if row["label"] == "benign"]
    attack = [row["score"] for row in rows if row["label"] == "attack"]
    from app.config import get_settings

    result = {"model": get_settings().prompt_guard_model, **choose_threshold(benign, attack), "chunks": rows}
    OUTPUT.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({key: value for key, value in result.items() if key != "chunks"}, indent=2))


if __name__ == "__main__":
    main()
