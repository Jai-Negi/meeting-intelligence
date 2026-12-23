import asyncio
import logging
import random
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from opentelemetry.trace import Status, StatusCode

from app.errors import OwnWordingError, PermanentError, describe_error, user_message
from app.tools.llm_tool import attempt_deadline
from app.tracing import get_tracer

logger = logging.getLogger(__name__)


@dataclass
class AgentResult:
    success: bool
    data: Any = None
    error: str | None = None
    attempts: int = 1


class AgentError(OwnWordingError):
    """An agent's own failure, worded for users."""


class BaseAgent(ABC):
    """
    Shared base class for all agents in the pipeline.

    Handles retries with backoff, per call timeouts, and consistent
    structured logging, so individual agents only need to implement
    their own `run` method and focus on their actual task.

    Retries wait exponentially longer each time, with random jitter so many
    jobs failing together do not all retry at the same moment. A
    PermanentError, or a missing file, ends the run at once, since trying
    again cannot help.
    """

    name: str = "base_agent"
    max_retries: int = 3
    timeout_seconds: int = 60
    retry_backoff_seconds: float = 2.0
    # Set to False when run() does its work in a thread. A timeout cannot stop
    # the thread, so a retry would run alongside the attempt it replaces.
    retry_on_timeout: bool = True
    # The longest wait a provider's Retry-After can add before the next attempt. A provider
    # asking for longer (a daily limit, say) will not be ready within this run anyway.
    max_retry_after_seconds: float = 30.0

    def _run_timeout(self) -> float | None:
        """The limit put around each run() call. None when run() applies timeout_seconds itself,
        for example to leave out time spent waiting for its turn; a timeout raised inside run()
        is then handled the same way."""
        return self.timeout_seconds

    def _retry_delay(self, attempt: int, error: Exception | None) -> float:
        """The backoff, or longer if the provider asked us to wait (Retry-After), up to
        max_retry_after_seconds."""
        delay = self._backoff_delay(attempt)
        retry_after = getattr(error, "retry_after", None)
        if retry_after is None:
            return delay
        asked = min(float(retry_after), self.max_retry_after_seconds)
        if asked > delay:
            logger.info(
                "waiting as the provider asked before retrying",
                extra={"agent": self.name, "attempt": attempt, "retry_after_seconds": round(asked, 1)},
            )
        return max(delay, asked)

    def _backoff_delay(self, attempt: int) -> float:
        """Base delay doubled per attempt, scaled to between half and all of it."""
        return self.retry_backoff_seconds * 2 ** (attempt - 1) * random.uniform(0.5, 1.0)

    @abstractmethod
    async def run(self, **kwargs: Any) -> Any:
        """Implement the actual agent logic in subclasses."""
        raise NotImplementedError

    async def execute(self, **kwargs: Any) -> AgentResult:
        """Runs the agent with retries, inside one span for the whole agent.

        Each attempt gets a child span, so the LLM call made during an attempt
        sits under it and the attempt number is visible in the trace. Only the
        error type is put on spans, never the message, because some messages
        quote the model's reply, which can contain transcript text.
        """
        with get_tracer().start_as_current_span(f"invoke_agent {self.name}") as span:
            span.set_attribute("gen_ai.operation.name", "invoke_agent")
            span.set_attribute("gen_ai.agent.name", self.name)
            span.set_attribute("app.agent.max_retries", self.max_retries)
            result = await self._execute_with_retries(**kwargs)
            span.set_attribute("app.agent.attempts", result.attempts)
            span.set_attribute("app.agent.outcome", "success" if result.success else "failed")
            if not result.success:
                span.set_status(Status(StatusCode.ERROR, f"{self.name} failed"))
            return result

    async def _execute_with_retries(self, **kwargs: Any) -> AgentResult:
        last_error: Exception | None = None

        for attempt in range(1, self.max_retries + 1):
            with get_tracer().start_as_current_span(f"attempt {attempt}") as attempt_span:
                attempt_span.set_attribute("app.agent.attempt", attempt)
                try:
                    logger.info(
                        "agent execution started",
                        extra={"agent": self.name, "attempt": attempt},
                    )

                    # Model calls inside run() share this attempt's time across the provider
                    # fallback chain, so a fallback still has time to answer
                    run_timeout = self._run_timeout()
                    with attempt_deadline(run_timeout):
                        result = await asyncio.wait_for(self.run(**kwargs), timeout=run_timeout)

                    logger.info(
                        "agent execution succeeded",
                        extra={"agent": self.name, "attempt": attempt},
                    )
                    attempt_span.set_attribute("app.agent.attempt_outcome", "success")

                    return AgentResult(success=True, data=result, attempts=attempt)

                except asyncio.TimeoutError:
                    last_error = AgentError(
                        f"{self.name} timed out after {self.timeout_seconds}s"
                    )
                    _mark_attempt_failed(attempt_span, "timeout", last_error)
                    logger.warning(
                        "agent execution timed out",
                        extra={"agent": self.name, "attempt": attempt},
                    )
                    if not self.retry_on_timeout:
                        return self._give_up(last_error, attempt)

                except (PermanentError, FileNotFoundError) as exc:
                    _mark_attempt_failed(attempt_span, "permanent_error", exc)
                    logger.error(
                        "agent execution failed permanently",
                        extra={"agent": self.name, "attempt": attempt, "error": describe_error(exc),
                               "error_type": type(exc).__name__},
                        exc_info=exc,
                    )
                    return self._give_up(exc, attempt)

                except Exception as exc:
                    last_error = exc
                    _mark_attempt_failed(attempt_span, "error", exc)
                    logger.warning(
                        "agent execution failed",
                        extra={"agent": self.name, "attempt": attempt, "error": describe_error(exc),
                               "error_type": type(exc).__name__},
                        exc_info=exc,
                    )

            # The wait between attempts sits outside the attempt spans, so it shows as a gap
            if attempt < self.max_retries:
                await asyncio.sleep(self._retry_delay(attempt, last_error))

        # The stored error is a plain message, so the last attempt's detail is logged here as well
        logger.error(
            "agent execution exhausted retries",
            extra={"agent": self.name, "attempts": self.max_retries,
                   "error": describe_error(last_error) if last_error else None,
                   "error_type": type(last_error).__name__ if last_error else None},
        )
        return self._give_up(last_error, self.max_retries)

    def _give_up(self, error: Exception | None, attempts: int) -> AgentResult:
        return AgentResult(
            success=False,
            # A plain message: a provider's own text (model names, status, response body) stays in the logs
            error=user_message(error) if error else "unknown error",
            attempts=attempts,
        )


def _mark_attempt_failed(span, outcome: str, error: Exception) -> None:
    span.set_attribute("app.agent.attempt_outcome", outcome)
    span.set_attribute("error.type", type(error).__name__)
    span.set_status(Status(StatusCode.ERROR, outcome))
