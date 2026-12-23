import asyncio
import logging
import uuid
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, UploadFile
from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.tools.validators import (
    UploadValidationError,
    allowed_extensions_for,
    validate_upload_name,
    validate_upload_size,
)
from app.agents.action_item_agent import ActionItemAgent
from app.agents.decision_agent import DecisionAgent
from app.agents.summary_agent import SummaryAgent
from app.agents.timeline_agent import TimelineAgent
from app.agents.transcription_agent import TranscriptionAgent
from app.config import get_settings
from app.errors import describe_error
from app.database.models import (
    ActionItem,
    Decision,
    Meeting,
    ResultFlag,
    Summary,
    TimelineEvent,
    Transcript,
    TranscriptSegment,
)
from app.database.session import SessionLocal, get_db
from app.guardrails.flags import Flag
from app.guardrails.grounding import grounding_flags
from app.guardrails.input_checks import input_flags, transcript_error
from app.guardrails.prompt_guard import prompt_injection_flags
from app.tools.llm_tool import meeting_token_budget, token_budget
from app.request_context import get_request_id
from app.schemas.meeting import (
    ActionItemResponse,
    DecisionResponse,
    FlagResponse,
    MeetingUploadResponse,
    SummaryResponse,
    TimelineEventResponse,
    TranscriptResponse,
    TranscriptSegmentResponse,
)
from app.tracing import get_tracer

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/meetings", tags=["meetings"])

settings = get_settings()


UNEXPECTED_ERROR_MESSAGE = "processing stopped because of an unexpected error, please retry"


async def _process_transcription(meeting_id: str, file_path: Path) -> None:
    """
    Background entry point for one meeting. Whatever goes wrong inside the
    pipeline, the meeting ends as completed or failed, never stuck on
    processing until the next restart.
    """
    # One root span per meeting job. Transcription and every agent run inside
    # it, so the whole job shows as a single trace.
    with get_tracer().start_as_current_span("process_meeting") as span:
        span.set_attribute("app.meeting.id", meeting_id)
        span.set_attribute("app.transcription.provider", settings.transcription_provider)
        request_id = get_request_id()
        if request_id is not None:
            span.set_attribute("app.request_id", request_id)

        try:
            await _run_pipeline(meeting_id, file_path)
        except Exception as exc:
            span.set_attribute("error.type", type(exc).__name__)
            logger.exception("pipeline crashed", extra={"meeting_id": meeting_id})
            await _mark_failed_if_processing(meeting_id, UNEXPECTED_ERROR_MESSAGE)

        _record_outcome(span, meeting_id)


def _record_outcome(span, meeting_id: str) -> None:
    """Puts the meeting's final status on its span, and marks the span as an error if it failed.

    Only the trace depends on this read, and the meeting's status is already saved, so a
    database error here (for example a lock) is logged and the span says the status is unknown.
    """
    db = SessionLocal()
    try:
        meeting = db.query(Meeting).filter_by(id=meeting_id).first()
        status = meeting.status if meeting is not None else "missing"
    except SQLAlchemyError as exc:
        logger.warning(
            "could not read the meeting's final status for its trace",
            extra={"meeting_id": meeting_id, "error": describe_error(exc), "error_type": type(exc).__name__},
        )
        status = "unknown"
    finally:
        db.close()

    span.set_attribute("app.meeting.status", status)
    # An unread status says nothing about the meeting, so the span is not marked as failed for it
    if status not in ("completed", "unknown"):
        span.set_status(Status(StatusCode.ERROR, f"meeting {status}"))


def _record_failed_steps(steps: list[str]) -> None:
    """Lists the pipeline steps that failed on the meeting's span."""
    trace.get_current_span().set_attribute("app.meeting.failed_steps", steps)


# Saving a failure is tried this many times, this many seconds apart, so a briefly locked
# database does not leave the meeting on "processing"
MARK_FAILED_ATTEMPTS = 2
MARK_FAILED_RETRY_SECONDS = 0.5


async def _mark_failed_if_processing(meeting_id: str, error: str) -> None:
    """Marks a meeting that is still processing as failed. A meeting that already finished is left alone.

    Each attempt uses a fresh session; closing a session rolls back whatever the failed attempt left
    half done. If every attempt fails, the meeting stays on "processing" until the next start-up,
    which marks it failed (fail_interrupted_jobs), and the error log says so.
    """
    for attempt in range(1, MARK_FAILED_ATTEMPTS + 1):
        db = SessionLocal()
        try:
            meeting = db.query(Meeting).filter_by(id=meeting_id).first()
            if meeting is not None and meeting.status == "processing":
                meeting.status = "failed"
                meeting.error = error
                db.commit()
            return
        except Exception:
            last_attempt = attempt == MARK_FAILED_ATTEMPTS
            logger.exception(
                "could not save the meeting as failed; it stays on processing until the next start-up"
                if last_attempt else "could not save the meeting as failed, trying again",
                extra={"meeting_id": meeting_id, "attempt": attempt},
            )
            if last_attempt:
                return
        finally:
            db.close()
        await asyncio.sleep(MARK_FAILED_RETRY_SECONDS)


async def _run_pipeline(meeting_id: str, file_path: Path) -> None:
    """
    Runs in the background after upload. Transcribes the recording,
    then if that succeeds, runs the summary, action item, timeline and
    decision agents on the resulting transcript, all at once since they
    are independent of one another. Opens its own database session
    since the request's session is already closed by the time this
    actually runs.
    """
    agent = TranscriptionAgent(model_size=settings.whisper_model_size)
    result = await agent.execute(file_path=file_path)

    db = SessionLocal()
    try:
        meeting = db.query(Meeting).filter_by(id=meeting_id).first()
        if meeting is None:
            logger.error("meeting not found for background job", extra={"meeting_id": meeting_id})
            return

        if not result.success:
            meeting.status = "failed"
            meeting.error = result.error
            db.commit()
            _record_failed_steps(["transcription"])
            return

        transcript = Transcript(
            meeting_id=meeting.id,
            text=result.data.text,
            language=result.data.language,
        )
        db.add(transcript)
        db.flush()

        for segment in result.data.segments:
            db.add(
                TranscriptSegment(
                    transcript_id=transcript.id,
                    start=segment.start,
                    end=segment.end,
                    text=segment.text,
                )
            )

        db.commit()

        flags: list[Flag] = []
        if settings.guardrail_input_checks:
            problem = transcript_error(result.data.text, settings.transcript_min_words, settings.transcript_max_chars)
            if problem is not None:
                meeting.status = "failed"
                meeting.error = problem
                db.commit()
                _record_failed_steps(["input_check"])
                return
            flags += input_flags(result.data.text)
        if settings.guardrail_prompt_guard:
            flags += await prompt_injection_flags(result.data.text, meeting_id=meeting_id)

        # Transcription succeeded, now run all four analysis agents
        # concurrently since none of them depend on each other. A
        # failure in any one of them does not affect the others or
        # roll back the transcript. The meeting stays "processing" until
        # they have finished, so a "completed" meeting always has its
        # full results.
        await _process_extractions(meeting_id=meeting_id, transcript_text=result.data.text, flags=flags)

    finally:
        db.close()


async def _process_extractions(meeting_id: str, transcript_text: str, flags: list[Flag] | None = None) -> None:
    flags = list(flags or [])
    action_agent = ActionItemAgent()
    timeline_agent = TimelineAgent()
    decision_agent = DecisionAgent()
    summary_agent = SummaryAgent()

    # One token budget shared by all four agents for this meeting, sized to the
    # transcript (0 means no budget)
    budget = meeting_token_budget(
        transcript_text, agents=len((action_agent, timeline_agent, decision_agent, summary_agent))
    )
    logger.info(
        "meeting token budget set",
        extra={
            "meeting_id": meeting_id,
            "token_budget": budget,
            "configured_token_budget": settings.guardrail_token_budget,
            "transcript_chars": len(transcript_text),
        },
    )
    with token_budget(budget):
        action_result, timeline_result, decision_result, summary_result = await asyncio.gather(
            action_agent.execute(transcript_text=transcript_text),
            timeline_agent.execute(transcript_text=transcript_text),
            decision_agent.execute(transcript_text=transcript_text),
            summary_agent.execute(transcript_text=transcript_text),
        )

    # The grounding check runs on its own: if it crashes, the four results are still saved,
    # without grounding flags, and the meeting says the flag checks could not run.
    flag_check_failed = False
    if settings.guardrail_grounding_flags:
        try:
            flags += grounding_flags(
                transcript_text,
                action_result.data if action_result.success else [],
                decision_result.data if decision_result.success else [],
                summary_result.data if summary_result.success else None,
            )
        except Exception:
            flag_check_failed = True
            logger.exception("grounding check crashed, saving the results without its flags",
                             extra={"meeting_id": meeting_id})

    steps = (
        ("action items", action_result),
        ("timeline", timeline_result),
        ("decisions", decision_result),
        ("summary", summary_result),
    )
    failures = [
        f"{step} could not be extracted: {result.error}"
        for step, result in steps
        if not result.success
    ]
    for step, result in steps:
        if not result.success:
            logger.warning(_STEP_FAILED_LOG[step], extra={"meeting_id": meeting_id, "error": result.error})
    # Partial results are kept, but a failed step is recorded on the meeting
    # so "no action items" can be told apart from "action items failed".
    # If every step failed there is nothing useful, so the meeting fails
    # and can be retried. A failed flag check never fails the meeting.
    status = "failed" if len(failures) == len(steps) else "completed"
    failed_steps = [step for step, result in steps if not result.success]
    if flag_check_failed:
        # First, before the "<step> could not be extracted" entries, so the results page shows it
        # as its own message instead of reading it as part of the last failed step's reason
        failures.insert(0, FLAG_CHECK_FAILED_MESSAGE)
        failed_steps.append("flag checks")
    _record_failed_steps(failed_steps)

    results = (action_result, timeline_result, decision_result, summary_result)
    # A briefly locked database gets a second try. If saving still fails, the flags are left
    # out in case they are the cause, so the four results are not thrown away. Only when the
    # results themselves cannot be saved does the error reach the crash handler.
    attempts = (flags, flags, None)
    for attempt, attempt_flags in enumerate(attempts, start=1):
        error_parts = failures if attempt_flags is not None or not flags else [FLAG_SAVE_FAILED_MESSAGE, *failures]
        try:
            _save_extractions(meeting_id, results, attempt_flags or [], status, "; ".join(error_parts) or None)
        except Exception:
            if attempt == len(attempts):
                raise
            logger.exception("could not save the results, trying again",
                             extra={"meeting_id": meeting_id, "attempt": attempt})
            await asyncio.sleep(SAVE_RETRY_SECONDS)
            continue
        if attempt_flags:
            trace.get_current_span().set_attribute("app.meeting.flags", [flag.code for flag in attempt_flags])
        logger.info("extractions saved", extra={"meeting_id": meeting_id})
        return


_STEP_FAILED_LOG = {
    "action items": "action item extraction failed",
    "timeline": "timeline extraction failed",
    "decisions": "decision extraction failed",
    "summary": "summary failed",
}
FLAG_CHECK_FAILED_MESSAGE = ("flag checks could not run: an unexpected error stopped them, so owners, dates and numbers "
                             "were not checked against the transcript")
FLAG_SAVE_FAILED_MESSAGE = "flag checks could not be saved: the results were saved without their flags"
SAVE_RETRY_SECONDS = 0.5


def _save_extractions(meeting_id: str, results: tuple, flags: list[Flag], status: str, error: str | None) -> None:
    """Saves the four agents' results, the flags and the meeting's final status in one commit.
    A failed commit leaves nothing behind: closing the session rolls it back."""
    action_result, timeline_result, decision_result, summary_result = results
    db = SessionLocal()
    try:
        if summary_result.success:
            db.add(
                Summary(
                    meeting_id=meeting_id,
                    overview=summary_result.data.overview,
                    key_points=summary_result.data.key_points,
                )
            )

        if action_result.success:
            for item in action_result.data:
                db.add(
                    ActionItem(
                        meeting_id=meeting_id,
                        description=item.description,
                        owner=item.owner,
                        due_date=item.due_date,
                    )
                )

        if timeline_result.success:
            for event in timeline_result.data:
                db.add(
                    TimelineEvent(
                        meeting_id=meeting_id,
                        topic=event.topic,
                        summary=event.summary,
                        approx_time=event.approx_time,
                    )
                )

        if decision_result.success:
            for decision in decision_result.data:
                db.add(
                    Decision(
                        meeting_id=meeting_id,
                        decision=decision.decision,
                        context=decision.context,
                    )
                )

        for flag in flags:
            db.add(ResultFlag(meeting_id=meeting_id, kind=flag.kind, item_index=flag.item_index,
                              code=flag.code, detail=flag.detail))

        meeting = db.query(Meeting).filter_by(id=meeting_id).first()
        if meeting is not None:
            meeting.status = status
            meeting.error = error

        db.commit()
    finally:
        db.close()


UPLOAD_CHUNK_BYTES = 1024 * 1024


@router.post("/upload", response_model=MeetingUploadResponse)
async def upload_meeting(
    background_tasks: BackgroundTasks,
    file: UploadFile,
    db: Session = Depends(get_db),
) -> MeetingUploadResponse:
    try:
        validate_upload_name(
            file.filename, allowed_extensions_for(settings.transcription_provider)
        )
    except UploadValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)

    job_id = str(uuid.uuid4())
    # Keep only the final name component so a filename such as "../../x.mp3"
    # or "C:\\temp\\x.mp3" can never place the file outside the uploads folder.
    safe_name = Path(file.filename.replace("\\", "/")).name
    destination = upload_dir / f"{job_id}_{safe_name}"

    # Copy the upload to disk in chunks rather than reading it all into memory.
    # Bodies well over the limit were already refused before being stored
    # (app/upload_limit.py); this check applies the exact limit to the file itself.
    max_size_mb = settings.effective_max_upload_mb
    max_size_bytes = max_size_mb * 1024 * 1024
    size_bytes = 0
    # The file is removed whenever the upload does not end with a saved meeting: a refused
    # file, a full disk, a cancelled request or a failed commit, so no file is left behind
    # that no meeting points to.
    try:
        with destination.open("wb") as out:
            while chunk := await file.read(UPLOAD_CHUNK_BYTES):
                size_bytes += len(chunk)
                if size_bytes > max_size_bytes:
                    raise UploadValidationError(f"file exceeds the {max_size_mb}MB limit")
                out.write(chunk)
        validate_upload_size(size_bytes, max_size_mb)

        meeting = Meeting(
            id=job_id,
            filename=file.filename,
            file_path=str(destination),
            status="processing",
        )
        db.add(meeting)
        db.commit()
    except UploadValidationError as exc:
        destination.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=str(exc))
    except BaseException as exc:
        destination.unlink(missing_ok=True)
        logger.warning(
            "upload not saved, its file was removed",
            extra={"job_id": job_id, "error_type": type(exc).__name__},
        )
        raise

    logger.info(
        "meeting uploaded", extra={"job_id": job_id, "uploaded_filename": file.filename}
    )

    background_tasks.add_task(_process_transcription, job_id, destination)

    return MeetingUploadResponse(job_id=job_id, filename=file.filename, status="processing")


@router.get("/{job_id}", response_model=TranscriptResponse)
async def get_transcript(job_id: str, db: Session = Depends(get_db)) -> TranscriptResponse:
    meeting = db.query(Meeting).filter_by(id=job_id).first()

    if meeting is None:
        raise HTTPException(status_code=404, detail="job not found")

    action_items = [
        ActionItemResponse(description=a.description, owner=a.owner, due_date=a.due_date)
        for a in meeting.action_items
    ]
    timeline = [
        TimelineEventResponse(topic=t.topic, summary=t.summary, approx_time=t.approx_time)
        for t in meeting.timeline_events
    ]
    decisions = [
        DecisionResponse(decision=d.decision, context=d.context) for d in meeting.decisions
    ]
    flags = [
        FlagResponse(kind=f.kind, item_index=f.item_index, code=f.code, detail=f.detail)
        for f in meeting.flags
    ]
    summary = (
        SummaryResponse(overview=meeting.summary.overview, key_points=meeting.summary.key_points)
        if meeting.summary is not None
        else None
    )

    if meeting.transcript is None:
        return TranscriptResponse(
            job_id=job_id,
            status=meeting.status,
            filename=meeting.filename,
            created_at=meeting.created_at,
            summary=summary,
            action_items=action_items,
            timeline=timeline,
            decisions=decisions,
            flags=flags,
            error=meeting.error,
        )

    return TranscriptResponse(
        job_id=job_id,
        status=meeting.status,
        filename=meeting.filename,
        created_at=meeting.created_at,
        text=meeting.transcript.text,
        language=meeting.transcript.language,
        segments=[
            TranscriptSegmentResponse(start=s.start, end=s.end, text=s.text)
            for s in meeting.transcript.segments
        ],
        summary=summary,
        action_items=action_items,
        timeline=timeline,
        decisions=decisions,
        flags=flags,
        error=meeting.error,
    )
