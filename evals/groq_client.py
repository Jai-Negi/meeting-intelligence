"""A small Groq chat client for the evaluation scripts.

It always asks for strict JSON schema output, so every reply is valid JSON in
the requested shape. On a rate limit (429) or a server error (5xx) it waits and
tries again, using Groq's retry-after header when there is one. The API key is
read through the app's settings and is never printed or put in an error.
"""

import json
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import httpx

GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
RETRYABLE_STATUSES = {429, 500, 502, 503, 504}


class GroqClientError(Exception):
    pass


class GroqLimitReached(GroqClientError):
    """Groq asked us to wait far longer than a per-minute limit would, which means a daily
    limit. Waiting would stall the run for hours, so the caller should stop cleanly instead."""


@dataclass
class JSONReply:
    data: Any
    model: str
    input_tokens: int | None
    output_tokens: int | None
    reasoning_tokens: int | None


def load_api_key() -> str:
    """Reads the Groq key the same way the app does, from backend settings."""
    backend_dir = Path(__file__).resolve().parents[1] / "backend"
    if str(backend_dir) not in sys.path:
        sys.path.insert(0, str(backend_dir))
    from app.config import Settings

    # The env file path is given explicitly so this works from any folder
    key = Settings(_env_file=backend_dir / ".env").groq_api_key
    if not key:
        raise GroqClientError("GROQ_API_KEY is not set in backend/.env")
    return key


class GroqJSONClient:
    def __init__(
        self,
        api_key: str,
        max_attempts: int = 8,
        base_delay_seconds: float = 2.0,
        rate_limit_min_wait_seconds: float = 10.0,
        max_wait_seconds: float = 60.0,
        expected_call_tokens: int = 3000,
        timeout_seconds: float = 120.0,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._api_key = api_key
        self._max_attempts = max_attempts
        self._base_delay = base_delay_seconds
        self._rate_limit_min_wait = rate_limit_min_wait_seconds
        self._max_wait = max_wait_seconds
        self._expected_call_tokens = expected_call_tokens
        self._timeout = timeout_seconds
        self._transport = transport
        self._sleep = sleep
        self._clock = clock
        # Per model: (tokens left this minute, clock time when the minute resets),
        # taken from Groq's rate limit headers on the last reply
        self._token_budget: dict[str, tuple[int, float]] = {}

    def chat_json(
        self,
        model: str,
        system: str,
        user: str,
        schema: dict,
        schema_name: str,
        max_output_tokens: int = 8000,
        temperature: float | None = None,
    ) -> JSONReply:
        body = {
            "model": model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema_name, "strict": True, "schema": schema},
            },
            "max_completion_tokens": max_output_tokens,
        }
        # Left out unless set, so the model's default applies
        if temperature is not None:
            body["temperature"] = temperature
        response = self._post_with_retries(body, model)
        data = response.json()
        try:
            content = data["choices"][0]["message"]["content"]
            parsed = json.loads(content)
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise GroqClientError(f"{model} returned an unexpected reply shape: {type(exc).__name__}") from exc

        usage = data.get("usage") or {}
        return JSONReply(
            data=parsed,
            model=data.get("model") or model,
            input_tokens=usage.get("prompt_tokens"),
            output_tokens=usage.get("completion_tokens"),
            reasoning_tokens=(usage.get("completion_tokens_details") or {}).get("reasoning_tokens"),
        )

    def _post_with_retries(self, body: dict, model: str) -> httpx.Response:
        headers = {"Authorization": f"Bearer {self._api_key}"}
        last_problem = ""
        self._wait_for_token_budget(model)
        for attempt in range(1, self._max_attempts + 1):
            try:
                with httpx.Client(timeout=self._timeout, transport=self._transport) as client:
                    response = client.post(GROQ_CHAT_URL, headers=headers, json=body)
            except httpx.TransportError as exc:
                last_problem = f"network error ({type(exc).__name__})"
                response = None

            if response is not None:
                if response.status_code == 200:
                    self._remember_token_budget(model, response)
                    return response
                last_problem = f"HTTP {response.status_code}{_error_labels(response)}"
                if response.status_code == 429:
                    retry_after = parse_duration_seconds(response.headers.get("retry-after")) or 0.0
                    if retry_after > self._max_wait * 2:
                        raise GroqLimitReached(f"{model} limit reached, Groq asked to wait {round(retry_after)}s")
                if response.status_code not in RETRYABLE_STATUSES:
                    # Only the status, never the body, which can echo the request
                    raise GroqClientError(f"{model} rejected the request: {last_problem}")

            if attempt < self._max_attempts:
                self._sleep(self._wait_seconds(response, attempt))

        raise GroqClientError(f"{model} failed after {self._max_attempts} attempts: {last_problem}")

    def _wait_for_token_budget(self, model: str) -> None:
        """Pauses before a call that would probably not fit in this minute's token limit.

        Waiting here is cheaper than being refused with a 429 and retrying.
        """
        budget = self._token_budget.get(model)
        if budget is None:
            return
        remaining, resets_at = budget
        now = self._clock()
        if remaining < self._expected_call_tokens and resets_at > now:
            self._sleep(resets_at - now + 0.5)

    def _remember_token_budget(self, model: str, response: httpx.Response) -> None:
        remaining = response.headers.get("x-ratelimit-remaining-tokens")
        reset = parse_duration_seconds(response.headers.get("x-ratelimit-reset-tokens"))
        if remaining is not None and remaining.isdigit() and reset is not None:
            self._token_budget[model] = (int(remaining), self._clock() + reset)

    def _wait_seconds(self, response: httpx.Response | None, attempt: int) -> float:
        """How long to wait before the next attempt.

        After a rate limit (429) the wait is at least retry-after and at least
        rate_limit_min_wait_seconds, because the per minute limit takes a while
        to free up. Waits double with each attempt and never exceed max_wait_seconds.
        """
        backoff = self._base_delay * 2 ** (attempt - 1)
        if response is not None and response.status_code == 429:
            retry_after = parse_duration_seconds(response.headers.get("retry-after")) or 0.0
            backoff = max(backoff, retry_after + 0.5, self._rate_limit_min_wait)
        return min(backoff, self._max_wait)


def _error_labels(response: httpx.Response) -> str:
    """Groq's short error type and code, such as rate_limit_exceeded. Never the message,
    which can quote the request."""
    try:
        error = response.json().get("error", {})
    except (ValueError, AttributeError):
        return ""
    if not isinstance(error, dict):
        return ""
    labels = [str(error[key]) for key in ("type", "code") if error.get(key)]
    return f" ({', '.join(labels)})" if labels else ""


def parse_duration_seconds(value: str | None) -> float | None:
    """Reads Groq's durations: "7", "2.639s", "120ms", "1m26.4s" or "1h2m3s"."""
    if not value:
        return None
    value = value.strip()
    try:
        return float(value)
    except ValueError:
        pass
    parts = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m(?!s))?(?:([\d.]+)s)?(?:([\d.]+)ms)?", value)
    if not parts or not any(parts.groups()):
        return None
    hours, minutes, seconds, millis = (float(group) if group else 0.0 for group in parts.groups())
    return hours * 3600 + minutes * 60 + seconds + millis / 1000


def schema_key_order_problems(schema: dict, path: str = "$") -> list[str]:
    """Objects in a JSON schema whose keys are not in alphabetical order.

    Groq's strict mode writes keys in alphabetical order, whatever order the
    schema lists them in. Schemas that need a reason before a verdict, or
    per-item verdicts before overall scores, use prefixed names (a_, b_, z_)
    so alphabetical order is the intended order. Listing them in that same
    order in the schema keeps the code readable, and this check enforces it.
    """
    problems = []
    properties = schema.get("properties")
    if isinstance(properties, dict):
        keys = list(properties)
        if keys != sorted(keys):
            problems.append(f"{path}: {keys} is not in alphabetical order")
        for key, child in properties.items():
            problems += schema_key_order_problems(child, f"{path}.{key}")
    items = schema.get("items")
    if isinstance(items, dict):
        problems += schema_key_order_problems(items, f"{path}[]")
    return problems
