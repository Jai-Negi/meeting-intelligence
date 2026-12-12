import logging
from collections.abc import Collection
from dataclasses import dataclass

from app.agents.base_agent import AgentError, BaseAgent
from pydantic import ValidationError

from app.config import get_settings
from app.errors import PermanentError
from app.guardrails.prompting import system_prompt, transcript_block
from app.guardrails.schemas import EMAIL_SCHEMA, EmailOut
from app.tools.json_reply import JSONReplyError, parse_json_reply
from app.tools.llm_tool import generate_completion

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You write follow up emails after meetings.

You are given the meeting transcript, plus the action items and decisions that were already extracted from it. Write a short, clear, professional email that the person who ran the meeting could send to the attendees.

Rules:
- Only use facts that appear in the transcript, the action items or the decisions. Never invent names, dates, numbers or commitments.
- Start with a one line greeting such as "Hi all,".
- Give a two or three sentence summary of what the meeting covered.
- If there are decisions, list them under a line that says "Decisions".
- If there are action items, list each one under a line that says "Action items", with the owner and due date when they are known.
- End with a brief closing and the sign off "[Your name]".
- Use plain text only. No markdown, no bold, no bullet symbols other than a simple dash.
- Keep it under 250 words.

Respond with ONLY a JSON object, no commentary and no code fences, in exactly this shape:
{"subject": "short subject line", "body": "the full email body"}"""


class EmailAgentError(AgentError):
    """Raised when the model's reply cannot be turned into an email draft."""


class UnknownStepError(EmailAgentError, PermanentError):
    """A step name the email agent does not know. A caller mistake, so it is never retried."""


@dataclass
class EmailDraft:
    subject: str
    body: str


# Steps whose failure the email can be told about, named as the pipeline names them
UNAVAILABLE_STEPS = ("action items", "decisions")


def _not_extracted(step: str) -> str:
    """Said in place of a list whose step failed, so the email does not claim there were none."""
    return f"Not available: the {step} could not be extracted from this meeting. Do not say there were none."


def _format_action_items(action_items: list[dict], unavailable: bool = False) -> str:
    if unavailable:
        return _not_extracted("action items")
    if not action_items:
        return "None recorded."

    lines = []
    for item in action_items:
        details = [part for part in (item.get("owner"), item.get("due_date")) if part]
        suffix = f" ({', '.join(details)})" if details else ""
        lines.append(f"- {item['description']}{suffix}")
    return "\n".join(lines)


def _format_decisions(decisions: list[dict], unavailable: bool = False) -> str:
    if unavailable:
        return _not_extracted("decisions")
    if not decisions:
        return "None recorded."

    lines = []
    for item in decisions:
        context = f" ({item['context']})" if item.get("context") else ""
        lines.append(f"- {item['decision']}{context}")
    return "\n".join(lines)


class EmailAgent(BaseAgent):
    name = "email_agent"
    max_retries = 3
    timeout_seconds = 90

    async def run(
        self,
        transcript_text: str,
        action_items: list[dict] | None = None,
        decisions: list[dict] | None = None,
        unavailable: Collection[str] = (),
    ) -> EmailDraft:
        """unavailable names the steps that failed for this meeting, from UNAVAILABLE_STEPS.
        Their lists are described as not extracted rather than as empty. Any other name
        raises UnknownStepError."""
        if not transcript_text or not transcript_text.strip():
            raise EmailAgentError("there is no transcript text to write an email from")
        unknown = set(unavailable) - set(UNAVAILABLE_STEPS)
        if unknown:
            raise UnknownStepError(f"unknown unavailable steps: {', '.join(sorted(unknown))}")

        structured = get_settings().guardrail_structured_output
        # With every guardrail off this is exactly the prompt used before the guardrails
        prompt = (
            f"{transcript_block(transcript_text, separator=chr(10))}\n\n"
            f"Action items:\n{_format_action_items(action_items or [], 'action items' in unavailable)}\n\n"
            f"Decisions:\n{_format_decisions(decisions or [], 'decisions' in unavailable)}"
        )

        raw = await generate_completion(
            prompt=prompt,
            system=system_prompt(SYSTEM_PROMPT),
            response_schema=EMAIL_SCHEMA if structured else None,
            schema_name="email",
        )
        return self._parse_response(raw)

    def _parse_response(self, raw: str) -> EmailDraft:
        try:
            parsed = parse_json_reply(raw)
        except JSONReplyError as exc:
            raise EmailAgentError(f"the model did not return valid JSON: {exc}") from exc

        if get_settings().guardrail_structured_output:
            try:
                email = EmailOut.model_validate(parsed)
            except ValidationError as exc:
                # The error count only: the messages quote the invalid values
                raise EmailAgentError(f"the email failed validation ({exc.error_count()} problems)") from None
            return EmailDraft(subject=email.subject, body=email.body)

        if not isinstance(parsed, dict):
            raise EmailAgentError("the model returned JSON that was not an object")

        subject = parsed.get("subject")
        body = parsed.get("body")
        if not isinstance(subject, str) or not subject.strip():
            raise EmailAgentError("the model's reply had no subject")
        if not isinstance(body, str) or not body.strip():
            raise EmailAgentError("the model's reply had no body")

        return EmailDraft(subject=subject.strip(), body=body.strip())
