"""SQLAlchemy 2.x ORM models for AceOS."""

import uuid
from datetime import date, datetime, timezone
from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .db import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _new_id() -> str:
    return str(uuid.uuid4())


class StudySession(Base):
    """1. Device/session information (anonymous device UUID + exam setup)."""

    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_new_id)
    device_id: Mapped[str] = mapped_column(String(64), index=True)
    subject: Mapped[str] = mapped_column(String(200), default="Untitled Subject")
    exam_date: Mapped[str | None] = mapped_column(String(32), nullable=True)
    days_to_exam: Mapped[int] = mapped_column(Integer, default=12)
    study_hours_per_day: Mapped[float] = mapped_column(Float, default=4.0)
    topic_prompt: Mapped[str] = mapped_column(Text, default="")
    language: Mapped[str] = mapped_column(String(32), default="English")
    selected_outputs: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    documents: Mapped[list["Document"]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )
    runs: Mapped[list["ResearchRun"]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )
    research_questions: Mapped[list["ResearchQuestion"]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )
    reports: Mapped[list["ResearchReport"]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )
    audit_logs: Mapped[list["AuditLog"]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )
    study_plans: Mapped[list["StudyPlan"]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )
    quiz_attempts: Mapped[list["QuizAttempt"]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )
    learning_progress: Mapped[list["LearningProgress"]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )
    viva_sessions: Mapped[list["VivaSession"]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )
    flashcards: Mapped[list["Flashcard"]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )
    learning_notes: Mapped[list["LearningNote"]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )


class Document(Base):
    """2. Uploaded documents, links, and typed topics (stores file path references, not binary blobs)."""

    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_new_id)
    session_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("sessions.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(32))  # paper | syllabus | web | kb | topic
    title: Mapped[str] = mapped_column(String(255))
    storage_ref: Mapped[str | None] = mapped_column(String(512), nullable=True)
    mime_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    meta_label: Mapped[str | None] = mapped_column(String(128), nullable=True)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    paper_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    accessed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    file_size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sha256_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    extraction_status: Mapped[str] = mapped_column(String(32), default="completed")
    extraction_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    session: Mapped["StudySession"] = relationship(back_populates="documents")
    chunks: Mapped[list["DocumentChunk"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )
    citations: Mapped[list["SourceCitation"]] = relationship(back_populates="document")


class DocumentChunk(Base):
    """3. Extracted text chunks from documents (e.g., P2022-p3-c2)."""

    __tablename__ = "document_chunks"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_new_id)
    document_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    chunk_code: Mapped[str] = mapped_column(String(64), index=True)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    question_number: Mapped[str | None] = mapped_column(String(32), nullable=True)
    marks: Mapped[int | None] = mapped_column(Integer, nullable=True)
    chunk_order: Mapped[int] = mapped_column(Integer, default=0)
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    document: Mapped["Document"] = relationship(back_populates="chunks")
    citations: Mapped[list["SourceCitation"]] = relationship(back_populates="chunk")


class ResearchRun(Base):
    """5. Research runs executed for a session."""

    __tablename__ = "research_runs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_new_id)
    session_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("sessions.id", ondelete="CASCADE"), index=True
    )
    goal: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(32), default="pending")
    current_step: Mapped[int] = mapped_column(Integer, default=0)
    total_steps: Mapped[int] = mapped_column(Integer, default=0)
    is_replay: Mapped[bool] = mapped_column(Boolean, default=False)
    events_json: Mapped[list] = mapped_column(JSON, default=list)
    approval_request_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    ask_user_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    state_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    session: Mapped["StudySession"] = relationship(back_populates="runs")
    questions: Mapped[list["ResearchQuestion"]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )
    report: Mapped["ResearchReport | None"] = relationship(
        back_populates="run", cascade="all, delete-orphan", uselist=False
    )
    audit_logs: Mapped[list["AuditLog"]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )
    run_events: Mapped[list["RunEvent"]] = relationship(
        back_populates="run", cascade="all, delete-orphan", order_by="RunEvent.seq.asc()"
    )


class ResearchQuestion(Base):
    """4. Planner sub-questions tracked within a research run."""

    __tablename__ = "research_questions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_new_id)
    session_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("sessions.id", ondelete="CASCADE"), index=True
    )
    run_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("research_runs.id", ondelete="CASCADE"), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(32), default="Pending")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    session: Mapped["StudySession"] = relationship(back_populates="research_questions")
    run: Mapped["ResearchRun | None"] = relationship(back_populates="questions")


class ResearchReport(Base):
    """6. Structured exam intelligence report generated by a run."""

    __tablename__ = "research_reports"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_new_id)
    session_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("sessions.id", ondelete="CASCADE"), index=True
    )
    run_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("research_runs.id", ondelete="CASCADE"), unique=True
    )
    subject: Mapped[str] = mapped_column(String(200))
    stats_json: Mapped[dict] = mapped_column(JSON, default=dict)
    summary_json: Mapped[list] = mapped_column(JSON, default=list)
    heatmap_json: Mapped[list] = mapped_column(JSON, default=list)
    predicted_questions_json: Mapped[list] = mapped_column(JSON, default=list)
    conflicts_json: Mapped[list] = mapped_column(JSON, default=list)
    open_questions_json: Mapped[list] = mapped_column(JSON, default=list)
    sources_catalog_json: Mapped[dict] = mapped_column(JSON, default=dict)
    follow_ups_json: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    session: Mapped["StudySession"] = relationship(back_populates="reports")
    run: Mapped["ResearchRun"] = relationship(back_populates="report")
    citations: Mapped[list["SourceCitation"]] = relationship(
        back_populates="report", cascade="all, delete-orphan"
    )


class SourceCitation(Base):
    """7. Verified source citations linking report claims to stored document chunks."""

    __tablename__ = "source_citations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_new_id)
    report_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("research_reports.id", ondelete="CASCADE"), index=True
    )
    document_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    chunk_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("document_chunks.id", ondelete="SET NULL"), nullable=True
    )
    claim_id: Mapped[str] = mapped_column(String(64), index=True)
    claim_title: Mapped[str] = mapped_column(Text)
    snippet: Mapped[str] = mapped_column(Text)
    location_label: Mapped[str | None] = mapped_column(String(200), nullable=True)
    conflict_note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    flagged: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    report: Mapped["ResearchReport"] = relationship(back_populates="citations")
    document: Mapped["Document | None"] = relationship(back_populates="citations")
    chunk: Mapped["DocumentChunk | None"] = relationship(back_populates="citations")


class AuditLog(Base):
    """8. Timestamped audit trail of plans, approvals, rejections, and flags."""

    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_new_id)
    session_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("sessions.id", ondelete="CASCADE"), index=True
    )
    run_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("research_runs.id", ondelete="CASCADE"), nullable=True, index=True
    )
    event_type: Mapped[str] = mapped_column(String(64))
    detail: Mapped[str] = mapped_column(Text)
    actor: Mapped[str] = mapped_column(String(64), default="system")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    session: Mapped["StudySession"] = relationship(back_populates="audit_logs")
    run: Mapped["ResearchRun | None"] = relationship(back_populates="audit_logs")


class RunEvent(Base):
    """Persisted ordered SSE events emitted during a research run."""

    __tablename__ = "run_events"
    __table_args__ = (
        UniqueConstraint("run_id", "seq", name="uq_run_events_run_seq"),
        Index("ix_run_events_run_seq", "run_id", "seq"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_new_id)
    run_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("research_runs.id", ondelete="CASCADE"), index=True
    )
    seq: Mapped[int] = mapped_column(Integer)
    event_type: Mapped[str] = mapped_column(String(64))
    agent_name: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(32), default="OK")
    description: Mapped[str] = mapped_column(Text)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    run: Mapped["ResearchRun"] = relationship(back_populates="run_events")


class StudyPlan(Base):
    """9. Study plan metadata and readiness breakdown for a session."""

    __tablename__ = "study_plans"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_new_id)
    session_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("sessions.id", ondelete="CASCADE"), index=True
    )
    days_to_exam: Mapped[int] = mapped_column(Integer, default=12)
    daily_hours: Mapped[float] = mapped_column(Float, default=4.0)
    readiness_score: Mapped[int] = mapped_column(Integer, default=0)
    focus_next_json: Mapped[list] = mapped_column(JSON, default=list)
    review_today_json: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    session: Mapped["StudySession"] = relationship(back_populates="study_plans")
    tasks: Mapped[list["StudyTask"]] = relationship(
        back_populates="study_plan", cascade="all, delete-orphan"
    )


class StudyTask(Base):
    """10. Individual scheduled study tasks belonging to a study plan."""

    __tablename__ = "study_tasks"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_new_id)
    study_plan_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("study_plans.id", ondelete="CASCADE"), index=True
    )
    day_label: Mapped[str] = mapped_column(String(64))
    day_date: Mapped[str | None] = mapped_column(String(32), nullable=True)
    day_goal: Mapped[str] = mapped_column(String(300), default="")
    is_today: Mapped[bool] = mapped_column(Boolean, default=False)
    topic: Mapped[str] = mapped_column(String(200))
    hours: Mapped[float] = mapped_column(Float, default=1.0)
    priority: Mapped[str] = mapped_column(String(16), default="medium")
    task_type: Mapped[str] = mapped_column(String(32), default="study")
    done: Mapped[bool] = mapped_column(Boolean, default=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    study_plan: Mapped["StudyPlan"] = relationship(back_populates="tasks")


class QuizAttempt(Base):
    """11. Concept checks and quiz attempts with confidence and cognitive error classification."""

    __tablename__ = "quiz_attempts"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_new_id)
    session_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("sessions.id", ondelete="CASCADE"), index=True
    )
    concept: Mapped[str] = mapped_column(String(200))
    question: Mapped[str] = mapped_column(Text)
    selected_answer: Mapped[str] = mapped_column(Text)
    is_correct: Mapped[bool] = mapped_column(Boolean, default=False)
    confidence_pct: Mapped[int] = mapped_column(Integer, default=50)
    error_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    explanation: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    session: Mapped["StudySession"] = relationship(back_populates="quiz_attempts")


class LearningProgress(Base):
    """12. Aggregated topic mastery, forgotten concepts, and daily study time metrics."""

    __tablename__ = "learning_progress"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_new_id)
    session_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("sessions.id", ondelete="CASCADE"), index=True
    )
    topic: Mapped[str] = mapped_column(String(200))
    mastery_score: Mapped[int] = mapped_column(Integer, default=0)
    forgotten_count: Mapped[int] = mapped_column(Integer, default=0)
    last_missed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    study_minutes: Mapped[int] = mapped_column(Integer, default=0)
    recorded_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    confidence_pct: Mapped[int | None] = mapped_column(Integer, nullable=True)
    actual_score_pct: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    session: Mapped["StudySession"] = relationship(back_populates="learning_progress")


class VivaSession(Base):
    """13. Voice viva practice sessions."""

    __tablename__ = "viva_sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_new_id)
    session_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("sessions.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[str] = mapped_column(String(32), default="active")
    current_index: Mapped[int] = mapped_column(Integer, default=0)
    total_questions: Mapped[int] = mapped_column(Integer, default=5)
    average_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    questions_json: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    session: Mapped["StudySession"] = relationship(back_populates="viva_sessions")
    answers: Mapped[list["VivaAnswer"]] = relationship(
        back_populates="viva_session", cascade="all, delete-orphan"
    )


class VivaAnswer(Base):
    """14. Evaluated spoken/typed answers inside a voice viva session."""

    __tablename__ = "viva_answers"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_new_id)
    viva_session_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("viva_sessions.id", ondelete="CASCADE"), index=True
    )
    question_index: Mapped[int] = mapped_column(Integer)
    topic: Mapped[str] = mapped_column(String(120))
    citation_label: Mapped[str] = mapped_column(String(120))
    question_text: Mapped[str] = mapped_column(Text)
    transcript: Mapped[str] = mapped_column(Text)
    confidence_pct: Mapped[int] = mapped_column(Integer, default=50)
    score: Mapped[int] = mapped_column(Integer, default=0)
    good_points: Mapped[str] = mapped_column(Text, default="")
    missing_points: Mapped[str] = mapped_column(Text, default="")
    model_answer: Mapped[str] = mapped_column(Text, default="")
    feedback: Mapped[str] = mapped_column(Text, default="")
    citations_json: Mapped[list] = mapped_column(JSON, default=list)
    error_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    viva_session: Mapped["VivaSession"] = relationship(back_populates="answers")


class Flashcard(Base):
    """15. Source-grounded Q&A flashcards with spaced-review status."""

    __tablename__ = "flashcards"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_new_id)
    session_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("sessions.id", ondelete="CASCADE"), index=True
    )
    topic: Mapped[str] = mapped_column(String(200))
    front_question: Mapped[str] = mapped_column(Text)
    back_answer: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), default="new")  # new | known | needs_revision
    review_count: Mapped[int] = mapped_column(Integer, default=0)
    source_chunk_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    snippet: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    session: Mapped["StudySession"] = relationship(back_populates="flashcards")


class LearningNote(Base):
    """16. Concise topic-organized short revision notes with verified citations."""

    __tablename__ = "learning_notes"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_new_id)
    session_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("sessions.id", ondelete="CASCADE"), index=True
    )
    topic: Mapped[str] = mapped_column(String(200))
    subtopic: Mapped[str] = mapped_column(String(200), default="")
    title: Mapped[str] = mapped_column(String(255))
    summary: Mapped[str] = mapped_column(Text)
    formulas_json: Mapped[list] = mapped_column(JSON, default=list)
    examples_json: Mapped[list] = mapped_column(JSON, default=list)
    citations_json: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    session: Mapped["StudySession"] = relationship(back_populates="learning_notes")
