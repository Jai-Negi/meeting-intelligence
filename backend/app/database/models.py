import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


def _new_uuid() -> str:
    return str(uuid.uuid4())


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Meeting(Base):
    """
    One uploaded meeting recording and everything the pipeline
    produces from it. This is the top level record the rest of the
    schema hangs off of.
    """

    __tablename__ = "meetings"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_new_uuid)
    filename: Mapped[str] = mapped_column(String, nullable=False)
    file_path: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False, default="processing")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    transcript: Mapped["Transcript | None"] = relationship(
        back_populates="meeting", uselist=False, cascade="all, delete-orphan"
    )
    action_items: Mapped[list["ActionItem"]] = relationship(
        back_populates="meeting", cascade="all, delete-orphan"
    )
    timeline_events: Mapped[list["TimelineEvent"]] = relationship(
        back_populates="meeting", cascade="all, delete-orphan"
    )
    decisions: Mapped[list["Decision"]] = relationship(
        back_populates="meeting", cascade="all, delete-orphan"
    )
    summary: Mapped["Summary | None"] = relationship(
        back_populates="meeting", uselist=False, cascade="all, delete-orphan"
    )
    flags: Mapped[list["ResultFlag"]] = relationship(
        back_populates="meeting", cascade="all, delete-orphan"
    )


class Transcript(Base):
    """
    The full transcript produced by the transcription agent for a
    given meeting, along with its timestamped segments.
    """

    __tablename__ = "transcripts"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_new_uuid)
    meeting_id: Mapped[str] = mapped_column(ForeignKey("meetings.id"), nullable=False, unique=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    language: Mapped[str] = mapped_column(String, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    meeting: Mapped["Meeting"] = relationship(back_populates="transcript")
    segments: Mapped[list["TranscriptSegment"]] = relationship(
        back_populates="transcript", cascade="all, delete-orphan"
    )


class TranscriptSegment(Base):
    """A single timestamped chunk of a transcript."""

    __tablename__ = "transcript_segments"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_new_uuid)
    transcript_id: Mapped[str] = mapped_column(ForeignKey("transcripts.id"), nullable=False)
    start: Mapped[float] = mapped_column(Float, nullable=False)
    end: Mapped[float] = mapped_column(Float, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)

    transcript: Mapped["Transcript"] = relationship(back_populates="segments")


class ActionItem(Base):
    """
    A single action item extracted from a meeting. Populated by the
    action item agent once it is built, this table already exists so
    that agent has somewhere real to write to from the start.
    """

    __tablename__ = "action_items"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_new_uuid)
    meeting_id: Mapped[str] = mapped_column(ForeignKey("meetings.id"), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    owner: Mapped[str | None] = mapped_column(String, nullable=True)
    due_date: Mapped[str | None] = mapped_column(String, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    meeting: Mapped["Meeting"] = relationship(back_populates="action_items")


class TimelineEvent(Base):
    """
    A single topic discussed during a meeting, in the order it came
    up. Populated by the timeline agent.
    """

    __tablename__ = "timeline_events"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_new_uuid)
    meeting_id: Mapped[str] = mapped_column(ForeignKey("meetings.id"), nullable=False)
    topic: Mapped[str] = mapped_column(String, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    approx_time: Mapped[str | None] = mapped_column(String, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    meeting: Mapped["Meeting"] = relationship(back_populates="timeline_events")


class Decision(Base):
    """
    A concrete decision made during a meeting, as distinct from a
    topic that was merely discussed. Populated by the decision agent.
    """

    __tablename__ = "decisions"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_new_uuid)
    meeting_id: Mapped[str] = mapped_column(ForeignKey("meetings.id"), nullable=False)
    decision: Mapped[str] = mapped_column(Text, nullable=False)
    context: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    meeting: Mapped["Meeting"] = relationship(back_populates="decisions")


class Summary(Base):
    """
    A short overview of a meeting and its key points. Populated by the
    summary agent. It lives in its own table, one row per meeting, so that
    existing databases pick it up through create_all without a migration.
    """

    __tablename__ = "summaries"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_new_uuid)
    meeting_id: Mapped[str] = mapped_column(ForeignKey("meetings.id"), nullable=False, unique=True)
    overview: Mapped[str] = mapped_column(Text, nullable=False)
    key_points: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    meeting: Mapped["Meeting"] = relationship(back_populates="summary")


class ResultFlag(Base):
    """
    Something a guardrail noticed about a meeting's results, such as an owner the
    transcript never names. Flags are shown to the user and never remove a result.
    A new table, so create_all adds it to an existing database without touching
    the tables that are already there.
    """

    __tablename__ = "result_flags"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_new_uuid)
    meeting_id: Mapped[str] = mapped_column(ForeignKey("meetings.id"), nullable=False)
    # "meeting", "action_item", "decision" or "summary"
    kind: Mapped[str] = mapped_column(String, nullable=False)
    # Position of the item in its list, or None for the whole meeting or the summary
    item_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    code: Mapped[str] = mapped_column(String, nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    meeting: Mapped["Meeting"] = relationship(back_populates="flags")
