import logging
from dataclasses import dataclass
from typing import Any

from app.agents.base_agent import AgentError, BaseAgent
from app.config import get_settings
from app.guardrails.prompting import system_prompt, transcript_block
from app.guardrails.schemas import DECISIONS_SCHEMA, DecisionOut, unwrap_list, validate_items
from app.tools.json_reply import JSONReplyError, parse_json_reply
from app.tools.llm_tool import generate_completion

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You extract decisions that were made during a meeting from its transcript. "
    "A decision is something the group agreed on or committed to, not just a "
    "topic that was discussed without a clear conclusion. "
    "Respond with only a JSON array, no other text. "
    "Each item must have exactly these fields: "
    '"decision" (string, required, a clear statement of what was decided), '
    '"context" (string or null, one sentence on why this decision was made, '
    "if that is clear from the transcript). "
    "If no clear decisions were made, respond with an empty array: []"
)

# Added after the evaluation found tasks filed as decisions. Sent when DECISION_TASK_RULE is
# on (the default); off, the prompt is exactly the one used before, for the baseline.
TASK_RULE = (
    "A task that one person agreed to do, usually with a due date, is an action item, "
    "not a decision, so leave it out: 'Tom will fix the login bug by Wednesday' is a task. "
    "A decision is a choice about what the group will do or how: 'Move the release to Friday' "
    "or 'Use Inkwell Print as the supplier'. "
)
_RULE_AFTER = "without a clear conclusion. "

# Used when GUARDRAIL_STRUCTURED_OUTPUT is on: the reply is a JSON object whose one key, "decisions",
# holds the array, because Groq's strict schema mode needs an object at the top.
STRUCTURED_SYSTEM_PROMPT = SYSTEM_PROMPT.replace(
    "Respond with only a JSON array, no other text. ",
    'Respond with only a JSON object with one key, "decisions", holding an array. ',
).replace("respond with an empty array: []", 'respond with {"decisions": []}')


def decision_system_prompt(structured: bool) -> str:
    base = STRUCTURED_SYSTEM_PROMPT if structured else SYSTEM_PROMPT
    if get_settings().decision_task_rule:
        base = base.replace(_RULE_AFTER, _RULE_AFTER + TASK_RULE, 1)
    return base


@dataclass
class DecisionData:
    decision: str
    context: str | None


class DecisionAgentError(AgentError):
    pass


class DecisionAgent(BaseAgent):
    """
    Reads a meeting transcript and extracts the concrete decisions that
    were made, as distinct from topics that were merely discussed. This
    is the difference between "we talked about pricing" and
    "we decided to raise prices by 10 percent next quarter".
    """

    name = "decision_agent"
    max_retries = 3
    timeout_seconds = 90
    retry_backoff_seconds = 3.0

    async def run(self, transcript_text: str, **kwargs: Any) -> list[DecisionData]:
        structured = get_settings().guardrail_structured_output
        instruction = "Extract the decisions as a JSON array."
        if structured:
            instruction = instruction.replace("JSON array", "JSON object")
        # With every guardrail off this is exactly the prompt used before the guardrails
        prompt = f"{transcript_block(transcript_text)}\n\n{instruction}"

        raw_response = await generate_completion(
            prompt=prompt,
            system=system_prompt(decision_system_prompt(structured)),
            response_schema=DECISIONS_SCHEMA if structured else None,
            schema_name="decisions",
        )

        return self._parse_response(raw_response)

    def _parse_response(self, raw_response: str) -> list[DecisionData]:
        try:
            parsed = parse_json_reply(raw_response)
        except JSONReplyError as exc:
            logger.warning(
                "failed to parse decision response as json",
                # Only the length: the reply text can contain transcript content
                extra={"reply_length": len(raw_response or "")},
            )
            raise DecisionAgentError(f"could not parse LLM response as JSON: {exc}") from exc

        if get_settings().guardrail_structured_output:
            return self._validated(unwrap_list(parsed, "decisions"))

        if not isinstance(parsed, list):
            raise DecisionAgentError("expected a JSON array of decisions")

        decisions = []
        for entry in parsed:
            if not isinstance(entry, dict) or "decision" not in entry:
                logger.warning(
                    "skipping malformed decision entry",
                    # The type and keys only: the entry is model text that can contain transcript content
                    extra={"entry_type": type(entry).__name__, "keys": sorted(entry) if isinstance(entry, dict) else None},
                )
                continue

            decisions.append(
                DecisionData(
                    decision=entry["decision"],
                    context=entry.get("context"),
                )
            )

        return decisions

    def _validated(self, parsed) -> list[DecisionData]:
        """Validates each entry with Pydantic. Entries that fail are dropped and counted, never stored."""
        if not isinstance(parsed, list):
            raise DecisionAgentError("expected a JSON object holding an array of decisions")
        entries, dropped = validate_items(parsed, DecisionOut)
        if dropped:
            logger.warning("dropped entries that failed validation", extra={"agent": self.name, "dropped": dropped})
        return [DecisionData(decision=entry.decision, context=entry.context) for entry in entries]
