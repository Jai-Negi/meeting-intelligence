import logging
from dataclasses import dataclass
from typing import Any

from app.agents.base_agent import AgentError, BaseAgent
from app.config import get_settings
from app.guardrails.prompting import system_prompt, transcript_block
from app.guardrails.schemas import TIMELINE_SCHEMA, TimelineEventOut, unwrap_list, validate_items
from app.tools.json_reply import JSONReplyError, parse_json_reply
from app.tools.llm_tool import generate_completion

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You extract a timeline of topics discussed from a meeting transcript. "
    "Respond with only a JSON array, no other text. "
    "Each item must have exactly these fields: "
    '"topic" (string, required, a short label for what was being discussed), '
    '"summary" (string, required, one or two sentences on what was said about it), '
    '"approx_time" (string or null, a rough timestamp or position in the meeting '
    "if it is clear from the transcript, such as \"early in the meeting\" or an "
    "actual timestamp if one is present, otherwise null). "
    "List items in the order they occurred. "
    "If the transcript has no clear distinct topics, respond with an empty array: []"
)

# Used when GUARDRAIL_STRUCTURED_OUTPUT is on: the reply is a JSON object whose one key, "timeline",
# holds the array, because Groq's strict schema mode needs an object at the top.
STRUCTURED_SYSTEM_PROMPT = SYSTEM_PROMPT.replace(
    "Respond with only a JSON array, no other text. ",
    'Respond with only a JSON object with one key, "timeline", holding an array. ',
).replace("respond with an empty array: []", 'respond with {"timeline": []}')


@dataclass
class TimelineEventData:
    topic: str
    summary: str
    approx_time: str | None


class TimelineAgentError(AgentError):
    pass


class TimelineAgent(BaseAgent):
    """
    Reads a meeting transcript and produces an ordered timeline of the
    topics discussed, so someone can see the shape of the meeting
    without reading the full transcript.
    """

    name = "timeline_agent"
    max_retries = 3
    timeout_seconds = 90
    retry_backoff_seconds = 3.0

    async def run(self, transcript_text: str, **kwargs: Any) -> list[TimelineEventData]:
        structured = get_settings().guardrail_structured_output
        instruction = "Extract the timeline as a JSON array."
        if structured:
            instruction = instruction.replace("JSON array", "JSON object")
        # With every guardrail off this is exactly the prompt used before the guardrails
        prompt = f"{transcript_block(transcript_text)}\n\n{instruction}"

        raw_response = await generate_completion(
            prompt=prompt,
            system=system_prompt(STRUCTURED_SYSTEM_PROMPT if structured else SYSTEM_PROMPT),
            response_schema=TIMELINE_SCHEMA if structured else None,
            schema_name="timeline",
        )

        return self._parse_response(raw_response)

    def _parse_response(self, raw_response: str) -> list[TimelineEventData]:
        try:
            parsed = parse_json_reply(raw_response)
        except JSONReplyError as exc:
            logger.warning(
                "failed to parse timeline response as json",
                # Only the length: the reply text can contain transcript content
                extra={"reply_length": len(raw_response or "")},
            )
            raise TimelineAgentError(f"could not parse LLM response as JSON: {exc}") from exc

        if get_settings().guardrail_structured_output:
            return self._validated(unwrap_list(parsed, "timeline"))

        if not isinstance(parsed, list):
            raise TimelineAgentError("expected a JSON array of timeline events")

        events = []
        for entry in parsed:
            if not isinstance(entry, dict) or "topic" not in entry or "summary" not in entry:
                logger.warning(
                    "skipping malformed timeline entry",
                    # The type and keys only: the entry is model text that can contain transcript content
                    extra={"entry_type": type(entry).__name__, "keys": sorted(entry) if isinstance(entry, dict) else None},
                )
                continue

            events.append(
                TimelineEventData(
                    topic=entry["topic"],
                    summary=entry["summary"],
                    approx_time=entry.get("approx_time"),
                )
            )

        return events

    def _validated(self, parsed) -> list[TimelineEventData]:
        """Validates each entry with Pydantic. Entries that fail are dropped and counted, never stored."""
        if not isinstance(parsed, list):
            raise TimelineAgentError("expected a JSON object holding an array of timeline")
        entries, dropped = validate_items(parsed, TimelineEventOut)
        if dropped:
            logger.warning("dropped entries that failed validation", extra={"agent": self.name, "dropped": dropped})
        return [TimelineEventData(topic=entry.topic, summary=entry.summary, approx_time=entry.approx_time) for entry in entries]
