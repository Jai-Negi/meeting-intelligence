"""Local Whisper: the model is loaded once, one transcription runs at a time, the wait for a
turn is not timed, and a transcription that timed out keeps its turn until its thread ends."""

import asyncio
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from app.tools import whisper_tool


class _FakeWhisper:
    """Stands in for the whisper package. Each transcription can be held until a test lets it go."""

    def __init__(self, load_seconds=0.0):
        self.load_seconds = load_seconds
        self.loads = 0
        self.started = []
        self.running = 0
        self.most_at_once = 0
        self.hold: dict[str, threading.Event] = {}
        self.fail: set[str] = set()
        self._lock = threading.Lock()

    def load_model(self, model_size):
        with self._lock:
            self.loads += 1
        time.sleep(self.load_seconds)
        return SimpleNamespace(transcribe=self._transcribe)

    def _transcribe(self, path):
        name = path.rsplit("/", 1)[-1]
        with self._lock:
            self.started.append(name)
            self.running += 1
            self.most_at_once = max(self.most_at_once, self.running)
        try:
            if name in self.hold:
                assert self.hold[name].wait(timeout=5), "the test never let this transcription go"
            else:
                time.sleep(0.02)
            if name in self.fail:
                raise RuntimeError("whisper failed")
            if name in getattr(self, "undecodable", set()):
                raise RuntimeError("Failed to load audio: ffmpeg version 6 ... /srv/app/uploads/x.mp3: Invalid data found")
            return {"text": f"text of {name}", "language": "en", "segments": []}
        finally:
            with self._lock:
                self.running -= 1


@pytest.fixture
def whisper(monkeypatch, tmp_path):
    fake = _FakeWhisper()
    monkeypatch.setitem(sys.modules, "whisper", fake)
    monkeypatch.setattr(whisper_tool, "_model_cache", {})
    monkeypatch.setattr(whisper_tool, "_turn", whisper_tool._TranscriptionTurn())
    for name in ("a.mp3", "b.mp3", "c.mp3"):
        (tmp_path / name).write_bytes(b"audio")
    fake.dir = tmp_path
    return fake


def _audio(whisper, name):
    return whisper.dir / name


async def _until(condition, seconds=2.0):
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "timed out waiting for the condition"
        await asyncio.sleep(0.005)


def test_two_jobs_starting_together_load_the_model_once(whisper):
    whisper.load_seconds = 0.1
    threads = [threading.Thread(target=whisper_tool._load_model, args=("base",)) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert whisper.loads == 1


def test_only_one_transcription_runs_at_a_time(whisper):
    async def three_meetings():
        return await asyncio.gather(*(whisper_tool.transcribe_audio(_audio(whisper, n)) for n in ("a.mp3", "b.mp3", "c.mp3")))

    results = asyncio.run(three_meetings())

    assert [r.text for r in results] == ["text of a.mp3", "text of b.mp3", "text of c.mp3"]
    assert whisper.most_at_once == 1
    assert whisper.started == ["a.mp3", "b.mp3", "c.mp3"]  # in the order they asked


def test_time_waiting_for_a_turn_does_not_count_towards_the_timeout(whisper):
    whisper.hold["a.mp3"] = threading.Event()

    async def scenario():
        first = asyncio.create_task(whisper_tool.transcribe_audio(_audio(whisper, "a.mp3"), timeout_seconds=5))
        await _until(lambda: whisper.started == ["a.mp3"])
        second = asyncio.create_task(whisper_tool.transcribe_audio(_audio(whisper, "b.mp3"), timeout_seconds=0.2))
        await asyncio.sleep(0.4)  # the second waits twice as long as its own timeout
        whisper.hold["a.mp3"].set()
        return await first, await second

    first, second = asyncio.run(scenario())

    assert (first.text, second.text) == ("text of a.mp3", "text of b.mp3")


def test_a_timed_out_transcription_keeps_its_turn_until_its_thread_ends(whisper):
    whisper.hold["a.mp3"] = threading.Event()

    async def scenario():
        with pytest.raises(asyncio.TimeoutError):
            await whisper_tool.transcribe_audio(_audio(whisper, "a.mp3"), timeout_seconds=0.05)
        # The first thread is still running, so a retry has to wait for it
        retry = asyncio.create_task(whisper_tool.transcribe_audio(_audio(whisper, "b.mp3")))
        await asyncio.sleep(0.15)
        waited = list(whisper.started)
        whisper.hold["a.mp3"].set()
        return waited, await retry

    waited, retry = asyncio.run(scenario())

    assert waited == ["a.mp3"]
    assert retry.text == "text of b.mp3"
    assert whisper.most_at_once == 1


def test_a_failed_transcription_gives_its_turn_to_the_next(whisper):
    whisper.fail.add("a.mp3")

    async def scenario():
        with pytest.raises(RuntimeError, match="whisper failed"):
            await whisper_tool.transcribe_audio(_audio(whisper, "a.mp3"))
        return await asyncio.wait_for(whisper_tool.transcribe_audio(_audio(whisper, "b.mp3")), timeout=2)

    assert asyncio.run(scenario()).text == "text of b.mp3"


def test_a_job_cancelled_while_waiting_leaves_the_queue_without_taking_a_turn(whisper):
    whisper.hold["a.mp3"] = threading.Event()

    async def scenario():
        first = asyncio.create_task(whisper_tool.transcribe_audio(_audio(whisper, "a.mp3")))
        await _until(lambda: whisper.started == ["a.mp3"])
        cancelled = asyncio.create_task(whisper_tool.transcribe_audio(_audio(whisper, "b.mp3")))
        third = asyncio.create_task(whisper_tool.transcribe_audio(_audio(whisper, "c.mp3")))
        await asyncio.sleep(0.02)
        cancelled.cancel()
        whisper.hold["a.mp3"].set()
        await first
        return await asyncio.wait_for(third, timeout=2), cancelled.cancelled()

    third, was_cancelled = asyncio.run(scenario())

    assert was_cancelled
    assert third.text == "text of c.mp3"
    assert whisper.started == ["a.mp3", "c.mp3"]


def test_a_missing_file_is_refused_before_taking_a_turn(whisper):
    with pytest.raises(FileNotFoundError):
        asyncio.run(whisper_tool.transcribe_audio(whisper.dir / "missing.mp3"))

    # The turn is still free
    assert asyncio.run(whisper_tool.transcribe_audio(_audio(whisper, "a.mp3"))).text == "text of a.mp3"


def test_a_recording_ffmpeg_cannot_decode_is_a_plain_permanent_error(whisper):
    whisper.undecodable = {"a.mp3"}

    with pytest.raises(whisper_tool.UnreadableAudioError) as caught:
        asyncio.run(whisper_tool.transcribe_audio(_audio(whisper, "a.mp3")))

    assert str(caught.value) == "the recording could not be read as audio, check that the file plays"
    assert "Invalid data" in str(caught.value.__cause__)  # ffmpeg's output is kept for the logs


def test_any_other_whisper_failure_is_left_as_it_was(whisper):
    whisper.fail.add("a.mp3")

    with pytest.raises(RuntimeError, match="whisper failed"):
        asyncio.run(whisper_tool.transcribe_audio(_audio(whisper, "a.mp3")))
