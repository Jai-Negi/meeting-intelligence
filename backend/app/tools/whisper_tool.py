import asyncio
import contextvars
import logging
import threading
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.errors import PermanentError

logger = logging.getLogger(__name__)

_model_cache: dict[str, Any] = {}
# Two jobs starting together must not both load the model
_model_lock = threading.Lock()


class UnreadableAudioError(PermanentError):
    """Whisper could not decode the file. Trying again cannot help, and users need to know the
    recording itself is the problem (ffmpeg's own output stays in the logs)."""


# How Whisper's load_audio words an ffmpeg failure
_AUDIO_LOAD_FAILED = "Failed to load audio"


@dataclass
class TranscriptSegment:
    start: float
    end: float
    text: str


@dataclass
class TranscriptResult:
    text: str
    language: str
    segments: list[TranscriptSegment] = field(default_factory=list)


def _load_model(model_size: str):
    """
    Loads and caches the Whisper model in memory so repeated calls
    do not reload the model from disk every time.
    """
    with _model_lock:
        if model_size not in _model_cache:
            import whisper

            logger.info("loading whisper model", extra={"model_size": model_size})
            _model_cache[model_size] = whisper.load_model(model_size)

        return _model_cache[model_size]


class _TranscriptionTurn:
    """Lets one local transcription run at a time; the others wait for their turn in order.

    The turn is given back by the transcription's thread when it really ends, not when the job
    stops waiting for it: a timeout cannot stop a thread, so a job that timed out keeps the turn
    until its thread finishes, and a retry waits behind it instead of running alongside.
    Waiting is done on the event loop, so it can be cancelled and holds no thread.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._taken = False
        self._waiting: deque[tuple[asyncio.AbstractEventLoop, asyncio.Future]] = deque()

    async def take(self) -> None:
        loop = asyncio.get_running_loop()
        with self._lock:
            if not self._taken:
                self._taken = True
                return
            turn = loop.create_future()
            self._waiting.append((loop, turn))
        try:
            await turn
        except asyncio.CancelledError:
            with self._lock:
                if (loop, turn) in self._waiting:
                    # Still waiting: leave the queue, nothing to give back
                    self._waiting.remove((loop, turn))
                    raise
            # The turn was already handed over. If it reached this job, pass it on; if this job was
            # cancelled first, the hand-over itself passes it on (see _hand_over).
            if not turn.cancelled():
                self.give_back()
            raise

    def give_back(self) -> None:
        """Ends the current turn and starts the next. Safe to call from any thread."""
        with self._lock:
            if not self._waiting:
                self._taken = False
                return
            loop, turn = self._waiting.popleft()
        loop.call_soon_threadsafe(self._hand_over, turn)

    def _hand_over(self, turn: asyncio.Future) -> None:
        if turn.cancelled():
            self.give_back()
        else:
            turn.set_result(None)


_turn = _TranscriptionTurn()


async def transcribe_audio(
    file_path: str | Path, model_size: str = "base", timeout_seconds: float | None = None
) -> TranscriptResult:
    """
    Transcribes an audio file using Whisper.

    Whisper itself is synchronous and CPU or GPU bound, so the actual
    transcription runs in a background thread to avoid blocking the
    event loop while it works. One runs at a time (see _TranscriptionTurn).

    timeout_seconds limits the transcription itself; the time spent waiting
    for a turn does not count, so a queued meeting does not time out just
    because another one is long. A timeout raises asyncio.TimeoutError.
    """
    file_path = Path(file_path)

    if not file_path.exists():
        raise FileNotFoundError(f"audio file not found: {file_path}")

    def _run_transcription() -> dict:
        try:
            model = _load_model(model_size)
            return model.transcribe(str(file_path))
        finally:
            _turn.give_back()

    await _turn.take()
    logger.info("transcription started", extra={"file": str(file_path)})
    try:
        # Handed to a thread straight away, so once the turn is taken the thread always runs
        # and gives it back. The context is copied as asyncio.to_thread would.
        context = contextvars.copy_context()
        running = asyncio.get_running_loop().run_in_executor(None, context.run, _run_transcription)
    except BaseException:
        _turn.give_back()
        raise

    try:
        raw_result = await asyncio.wait_for(running, timeout=timeout_seconds)
    except RuntimeError as exc:
        if str(exc).startswith(_AUDIO_LOAD_FAILED):
            raise UnreadableAudioError("the recording could not be read as audio, check that the file plays") from exc
        raise

    segments = [
        TranscriptSegment(
            start=segment["start"], end=segment["end"], text=segment["text"].strip()
        )
        for segment in raw_result.get("segments", [])
    ]

    logger.info(
        "transcription completed",
        extra={"file": str(file_path), "segment_count": len(segments)},
    )

    return TranscriptResult(
        text=raw_result.get("text", "").strip(),
        language=raw_result.get("language", "unknown"),
        segments=segments,
    )
