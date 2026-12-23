import logging
from dataclasses import dataclass
from typing import Any

from app.agents.base_agent import AgentError, BaseAgent
from app.config import get_settings
from app.guardrails.prompting import system_prompt, transcript_block
from app.guardrails.schemas import ACTION_ITEMS_SCHEMA, ActionItemOut, unwrap_list, validate_items
from app.tools.json_reply import JSONReplyError, parse_json_reply
from app.tools.llm_tool import generate_completion

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You extract action items from meeting transcripts. "
    "Respond with only a JSON array, no other text. "
    "Each item must have exactly these fields: "
    '"description" (string, required), "owner" (string or null), '
    '"due_date" (string or null, use the format mentioned in the transcript '
    "as is, do not invent a date if none is mentioned). "
    "If there are no action items, respond with an empty array: []"
)

# Used when GUARDRAIL_STRUCTURED_OUTPUT is on: the reply is a JSON object whose one key, "action_items",
# holds the array, because Groq's strict schema mode needs an object at the top.
STRUCTURED_SYSTEM_PROMPT = SYSTEM_PROMPT.replace(
    "Respond with only a JSON array, no other text. ",
    'Respond with only a JSON object with one key, "action_items", holding an array. ',
).replace("respond with an empty array: []", 'respond with {"action_items": []}')


@dataclass
class ActionItemData:
    description: str
    owner: str | None
    due_date: str | None


class ActionItemAgentError(AgentError):
    pass


class ActionItemAgent(BaseAgent):
    """
    Reads a meeting transcript and extracts a structured list of
    action items using an LLM. Downstream, each item gets written to
    the action_items table against the originating meeting.
    """

    name = "action_item_agent"
    max_retries = 3
    timeout_seconds = 90
    retry_backoff_seconds = 3.0

    async def run(self, transcript_text: str, **kwargs: Any) -> list[ActionItemData]:
        structured = get_settings().guardrail_structured_output
        instruction = "Extract the action items as a JSON array."
        if structured:
            instruction = instruction.replace("JSON array", "JSON object")
        # With every guardrail off this is exactly the prompt used before the guardrails
        prompt = f"{transcript_block(transcript_text)}\n\n{instruction}"

        raw_response = await generate_completion(
            prompt=prompt,
            system=system_prompt(STRUCTURED_SYSTEM_PROMPT if structured else SYSTEM_PROMPT),
            response_schema=ACTION_ITEMS_SCHEMA if structured else None,
            schema_name="action_items",
        )

        return self._parse_response(raw_response)

    def _parse_response(self, raw_response: str) -> list[ActionItemData]:
        try:
            parsed = parse_json_reply(raw_response)
        except JSONReplyError as exc:
            logger.warning(
                "failed to parse action item response as json",
                # Only the length: the reply text can contain transcript content
                extra={"reply_length": len(raw_response or "")},
            )
            raise ActionItemAgentError(f"could not parse LLM response as JSON: {exc}") from exc

        if get_settings().guardrail_structured_output:
            return self._validated(unwrap_list(parsed, "action_items"))

        if not isinstance(parsed, list):
            raise ActionItemAgentError("expected a JSON array of action items")

        items = []
        for entry in parsed:
            if not isinstance(entry, dict) or "description" not in entry:
                logger.warning(
                    "skipping malformed action item entry",
                    # The type and keys only: the entry is model text that can contain transcript content
                    extra={"entry_type": type(entry).__name__, "keys": sorted(entry) if isinstance(entry, dict) else None},
                )
                continue

            items.append(
                ActionItemData(
                    description=entry["description"],
                    owner=entry.get("owner"),
                    due_date=entry.get("due_date"),
                )
            )

        return items

    def _validated(self, parsed) -> list[ActionItemData]:
        """Validates each entry with Pydantic. Entries that fail are dropped and counted, never stored."""
        if not isinstance(parsed, list):
            raise ActionItemAgentError("expected a JSON object holding an array of action items")
        entries, dropped = validate_items(parsed, ActionItemOut)
        if dropped:
            logger.warning("dropped entries that failed validation", extra={"agent": self.name, "dropped": dropped})
        return [ActionItemData(description=entry.description, owner=entry.owner, due_date=entry.due_date) for entry in entries]
