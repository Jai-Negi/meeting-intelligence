import logging
from dataclasses import dataclass, field
from typing import Any

from app.agents.base_agent import AgentError, BaseAgent
from pydantic import ValidationError

from app.config import get_settings
from app.guardrails.prompting import system_prompt, transcript_block
from app.guardrails.schemas import SUMMARY_SCHEMA, SummaryOut
from app.tools.json_reply import JSONReplyError, parse_json_reply
from app.tools.llm_tool import generate_completion

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You summarise meetings from their transcripts. "
    "Respond with only a JSON object, no other text, in exactly this shape: "
    '{"overview": "...", "key_points": ["...", "..."]}. '
    '"overview" (string, required) is two to four sentences on what the meeting '
    "was about and where it ended up. "
    '"key_points" (array of strings) lists the most important points raised, '
    "at most six, each one short sentence. "
    "Only use what is said in the transcript. Never invent names, numbers, dates "
    "or outcomes. If the transcript is too short to have key points, use an "
    "empty array."
)

MAX_KEY_POINTS = 6


@dataclass
class SummaryData:
    overview: str
    key_points: list[str] = field(default_factory=list)


class SummaryAgentError(AgentError):
    """Raised when the model's reply cannot be turned into a summary."""


class SummaryAgent(BaseAgent):
    """
    Reads a meeting transcript and writes a short overview plus a list of
    key points, so someone can understand the meeting at a glance before
    looking at the action items, decisions or full transcript.
    """

    name = "summary_agent"
    max_retries = 3
    timeout_seconds = 90
    retry_backoff_seconds = 3.0

    async def run(self, transcript_text: str, **kwargs: Any) -> SummaryData:
        if not transcript_text or not transcript_text.strip():
            raise SummaryAgentError("there is no transcript text to summarise")

        structured = get_settings().guardrail_structured_output
        # With every guardrail off this is exactly the prompt used before the guardrails
        prompt = f"{transcript_block(transcript_text)}\n\nSummarise the meeting as a JSON object."

        raw_response = await generate_completion(
            prompt=prompt,
            system=system_prompt(SYSTEM_PROMPT),
            response_schema=SUMMARY_SCHEMA if structured else None,
            schema_name="summary",
        )

        return self._parse_response(raw_response)

    def _parse_response(self, raw_response: str) -> SummaryData:
        try:
            parsed = parse_json_reply(raw_response)
        except JSONReplyError as exc:
            logger.warning(
                "failed to parse summary response as json",
                # Only the length: the reply text can contain transcript content
                extra={"reply_length": len(raw_response or "")},
            )
            raise SummaryAgentError(f"could not parse LLM response as JSON: {exc}") from exc

        if get_settings().guardrail_structured_output:
            return self._validated(parsed)

        if not isinstance(parsed, dict):
            raise SummaryAgentError("expected a JSON object with an overview and key points")

        overview = parsed.get("overview")
        if not isinstance(overview, str) or not overview.strip():
            raise SummaryAgentError("the model's reply had no overview")

        raw_points = parsed.get("key_points") or []
        if not isinstance(raw_points, list):
            raise SummaryAgentError("expected key_points to be a JSON array")

        key_points = []
        for point in raw_points:
            if not isinstance(point, str) or not point.strip():
                # The type only: the point is model text that can contain transcript content
                logger.warning("skipping malformed key point", extra={"entry_type": type(point).__name__})
                continue
            key_points.append(point.strip())

        return SummaryData(overview=overview.strip(), key_points=key_points[:MAX_KEY_POINTS])

    def _validated(self, parsed) -> SummaryData:
        """Validates the reply with Pydantic: an overview, and at most six short key points."""
        try:
            summary = SummaryOut.model_validate(parsed)
        except ValidationError as exc:
            # The error count only: the messages quote the invalid values
            raise SummaryAgentError(f"the summary failed validation ({exc.error_count()} problems)") from None
        points = [point for point in summary.key_points if point.strip()]
        return SummaryData(overview=summary.overview, key_points=points[:MAX_KEY_POINTS])
