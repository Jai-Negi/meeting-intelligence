"""Prompt injection scoring with Llama Prompt Guard 2 on Groq. Flags only, never blocks.

Prompt Guard reads at most 512 tokens, so the transcript is split into overlapping
windows of CHUNK_WORDS words (about 330 tokens, well inside the limit). Each window
gets a score from 0 to 1, the chance it contains an attack. The meeting is flagged
when the highest score reaches the threshold in settings, which was chosen from data
(see evals/prompt_guard_calibration.py). Any error is logged and the meeting is left
unflagged, because this check must never stop a meeting being processed.
"""

import logging

import httpx
from opentelemetry import trace

from app.config import get_settings
from app.errors import describe_error
from app.guardrails.flags import Flag

logger = logging.getLogger(__name__)

CHUNK_WORDS = 250
OVERLAP_WORDS = 50
GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"


def chunks(text: str, size: int = CHUNK_WORDS, overlap: int = OVERLAP_WORDS) -> list[str]:
    """Overlapping windows of words, so an attack split across a boundary is still read whole."""
    words = (text or "").split()
    if not words:
        return []
    step = size - overlap
    return [" ".join(words[start:start + size]) for start in range(0, max(len(words) - overlap, 1), step)]


async def score_chunks(texts: list[str], client: httpx.AsyncClient | None = None) -> list[float]:
    settings = get_settings()
    owns_client = client is None
    client = client or httpx.AsyncClient(timeout=30.0)
    scores = []
    try:
        for text in texts:
            response = await client.post(
                GROQ_CHAT_URL,
                headers={"Authorization": f"Bearer {settings.groq_api_key}"},
                json={"model": settings.prompt_guard_model, "messages": [{"role": "user", "content": text}]},
            )
            response.raise_for_status()
            scores.append(float(response.json()["choices"][0]["message"]["content"].strip()))
    finally:
        if owns_client:
            await client.aclose()
    return scores


async def prompt_injection_flags(
    text: str, client: httpx.AsyncClient | None = None, *, meeting_id: str | None = None
) -> list[Flag]:
    settings = get_settings()
    try:
        scores = await score_chunks(chunks(text), client)
    except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
        # Enough to tell which meeting went unchecked and why: an outage, a rate limit, a bad key
        # or a reply that could not be read
        status_code = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
        logger.warning("prompt guard check skipped", extra={
            "meeting_id": meeting_id,
            "error_type": type(exc).__name__,
            "status_code": status_code,
            "error": describe_error(exc),
        })
        return []
    highest = max(scores, default=0.0)
    span = trace.get_current_span()
    span.set_attribute("app.prompt_guard.max_score", highest)
    if highest < settings.prompt_guard_threshold:
        return []
    span.add_event("possible prompt injection", {"score": highest, "threshold": settings.prompt_guard_threshold})
    logger.warning("possible prompt injection in transcript",
                   extra={"meeting_id": meeting_id, "max_score": round(highest, 4),
                          "threshold": settings.prompt_guard_threshold})
    return [Flag("meeting", None, "possible_prompt_injection",
                 f"part of the transcript reads like an instruction to the AI (score {highest:.2f}); "
                 "results were still produced, so check them")]
