"""Pydantic v2 response schemas matching the AceOS frontend contract."""

from datetime import datetime
from typing import Any, Literal
from pydantic import AliasChoices, BaseModel, ConfigDict, Field


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str
    environment: str
    database: str
    ai_configured: bool


class SampleSourceItem(BaseModel):
    id: str
    kind: str
    name: str
    meta: str
    url: str | None = None
    accessedAt: str | None = None


class SampleSession(BaseModel):
    id: str
    subject: str
    examDate: str
    daysToExam: int
    studyHoursPerDay: int
    topicPrompt: str
    language: str
    selectedOutputs: list[str]
    sources: list[SampleSourceItem]


class SamplePlanStep(BaseModel):
    id: str
    title: str
    status: str


class SampleTraceEvent(BaseModel):
    id: str
    agent: str
    summary: str | None = None
    tool: str | None = None
    toolArgs: str | None = None
    status: str
    duration: str | None = None
    observation: str | None = None
    inputJson: dict[str, Any] | None = None
    outputJson: dict[str, Any] | None = None


class SampleApprovalRequest(BaseModel):
    id: str
    action: str
    risk: str
    reason: str
    status: str


class SampleAskUser(BaseModel):
    id: str
    question: str
    placeholder: str
    answeredValue: str | None = None


class SampleAuditLogItem(BaseModel):
    id: str
    time: str
    text: str


class SampleTraceRun(BaseModel):
    id: str
    goal: str
    status: str
    currentStep: int
    totalSteps: int
    isReplay: bool
    plan: list[SamplePlanStep]
    events: list[SampleTraceEvent]
    approvalRequest: SampleApprovalRequest
    askUser: SampleAskUser
    auditLog: list[SampleAuditLogItem]


class SampleSourceEntry(BaseModel):
    id: str
    kind: str
    kindLabel: str
    title: str
    location: str
    url: str | None = None
    accessedAt: str | None = None
    snippet: str
    conflictNote: str | None = None


class SampleReportStats(BaseModel):
    papersAnalysed: int
    questionsRead: int
    topicsScored: int
    conflictsFlagged: int


class SampleSummaryClaim(BaseModel):
    id: str
    text: str
    claimTitle: str
    supportsCount: int
    sourceIds: list[str]


class SampleHeatmapRow(BaseModel):
    id: str
    topic: str
    score: int
    papersCount: int
    totalPapers: int
    sourceIds: list[str]


class SamplePredictedQuestion(BaseModel):
    id: str
    question: str
    citationLabel: str
    confidence: str
    sourceIds: list[str]


class SampleConflictItem(BaseModel):
    id: str
    text: str
    sourceIds: list[str]


class SampleOpenQuestion(BaseModel):
    id: str
    text: str


class SampleSourceCounts(BaseModel):
    papers: int
    syllabus: int
    web: int
    kb: int
    conflicts: int


class SampleReport(BaseModel):
    subject: str
    stats: SampleReportStats
    summaryClaims: list[SampleSummaryClaim]
    heatmap: list[SampleHeatmapRow]
    predictedQuestions: list[SamplePredictedQuestion]
    conflicts: list[SampleConflictItem]
    openQuestions: list[SampleOpenQuestion]
    sourceCounts: SampleSourceCounts
    followUps: list[dict[str, Any]]


class SampleDataResponse(BaseModel):
    """Exact payload structure consumed by frontend/src/context/AceContext.jsx."""

    model_config = ConfigDict(extra="allow")

    session: SampleSession
    traceRun: SampleTraceRun
    sourcesCatalog: dict[str, SampleSourceEntry]
    report: SampleReport
    learnConcepts: list[dict[str, Any]]
    studyPlan: dict[str, Any]
    viva: dict[str, Any]
    progress: dict[str, Any]


# --- Phase 2B: Sessions, Documents, URLs, and Chunks ---


class SessionCreateRequest(BaseModel):
    subject: str = Field(default="Untitled Subject", max_length=200)
    exam_date: str | None = Field(
        default=None, validation_alias=AliasChoices("exam_date", "examDate")
    )
    days_to_exam: int = Field(
        default=12, ge=1, le=3650, validation_alias=AliasChoices("days_to_exam", "daysToExam")
    )
    study_hours_per_day: float = Field(
        default=4.0,
        ge=0.5,
        le=24.0,
        validation_alias=AliasChoices("study_hours_per_day", "studyHoursPerDay"),
    )
    topic_prompt: str = Field(
        default="", validation_alias=AliasChoices("topic_prompt", "topicPrompt")
    )
    language: str = Field(default="English", max_length=32)
    selected_outputs: list[str] = Field(
        default_factory=list,
        validation_alias=AliasChoices("selected_outputs", "selectedOutputs"),
    )


class DocumentResponse(BaseModel):
    id: str
    session_id: str
    kind: str
    title: str
    mime_type: str | None = None
    meta_label: str | None = None
    page_count: int | None = None
    paper_year: int | None = None
    url: str | None = None
    accessed_at: datetime | None = None
    file_size_bytes: int | None = None
    extraction_status: str
    extraction_note: str | None = None
    chunk_count: int = 0
    created_at: datetime


class DocumentChunkResponse(BaseModel):
    id: str
    document_id: str
    chunk_code: str
    page_number: int | None = None
    question_number: str | None = None
    marks: int | None = None
    chunk_order: int
    content: str
    created_at: datetime


class DocumentWithChunksResponse(BaseModel):
    document: DocumentResponse
    chunks: list[DocumentChunkResponse]


class SessionResponse(BaseModel):
    id: str
    device_id: str
    subject: str
    exam_date: str | None = None
    days_to_exam: int
    study_hours_per_day: float
    topic_prompt: str
    language: str
    selected_outputs: list[str]
    sources: list[DocumentResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class SessionSummary(BaseModel):
    """Compact row for the History page (no sources/chunks)."""

    id: str
    subject: str
    topic_prompt: str
    exam_date: str | None = None
    source_count: int
    latest_run_id: str | None = None
    latest_run_status: str | None = None
    has_report: bool = False
    created_at: datetime
    updated_at: datetime


class SessionListResponse(BaseModel):
    sessions: list[SessionSummary] = Field(default_factory=list)


class UrlSourceCreateRequest(BaseModel):
    url: str = Field(..., min_length=3, max_length=2048)
    title: str | None = Field(default=None, max_length=255)


class UploadResponse(BaseModel):
    session_id: str
    uploaded: list[DocumentResponse]


class SessionSourcesResponse(BaseModel):
    session_id: str
    total: int
    sources: list[DocumentResponse]


class SourceLookupResponse(BaseModel):
    document: DocumentResponse
    chunks: list[DocumentChunkResponse]


# --- Phase 3: LangGraph Research Runs, Approvals, Events, Reports & Follow-ups ---


class ResearchRunCreateRequest(BaseModel):
    goal: str | None = Field(default=None, max_length=500)
    idempotency_key: str | None = Field(
        default=None,
        max_length=128,
        validation_alias=AliasChoices("idempotency_key", "idempotencyKey"),
    )


class PlanStepSchema(BaseModel):
    id: str
    title: str = Field(..., min_length=1, max_length=300)
    status: str = "Pending"


class PlanUpdateRequest(BaseModel):
    plan: list[PlanStepSchema] = Field(..., min_length=1)


class ApprovalDecisionRequest(BaseModel):
    decision: Literal["approve", "reject"] = "approve"
    reason: str | None = Field(default=None, max_length=300)
    edited_plan: list[PlanStepSchema] | None = Field(
        default=None,
        validation_alias=AliasChoices("edited_plan", "editedPlan"),
    )
    wait: bool = False


class AskUserAnswerRequest(BaseModel):
    answer: str = Field(..., min_length=1, max_length=500)
    document_id: str | None = Field(
        default=None,
        validation_alias=AliasChoices("document_id", "documentId"),
    )


class RunEventResponse(BaseModel):
    id: str
    run_id: str
    seq: int
    event_type: str
    agent_name: str
    status: str
    description: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime


class AuditLogResponse(BaseModel):
    id: str
    time: str
    event_type: str
    text: str
    actor: str
    created_at: datetime


class ResearchRunResponse(BaseModel):
    id: str
    session_id: str
    goal: str
    status: str
    currentStep: int
    totalSteps: int
    isReplay: bool = False
    plan: list[PlanStepSchema] = Field(default_factory=list)
    events: list[RunEventResponse] = Field(default_factory=list)
    approvalRequest: dict[str, Any] | None = None
    askUser: dict[str, Any] | None = None
    auditLog: list[AuditLogResponse] = Field(default_factory=list)
    report_id: str | None = None
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime


class CitationDetailResponse(BaseModel):
    id: str
    claim_id: str
    claim_title: str
    document_id: str | None = None
    chunk_id: str | None = None
    source_title: str
    source_kind: str
    page_number: int | None = None
    question_number: str | None = None
    snippet: str
    conflict_note: str | None = None
    flagged: bool = False


class CitationFlagRequest(BaseModel):
    claim_id: str = Field(..., min_length=1, max_length=120)
    source_ids: list[str] = Field(default_factory=list)
    source_title: str | None = Field(default=None, max_length=255)
    flagged: bool = True


class CitationFlagResponse(BaseModel):
    run_id: str
    claim_id: str
    flagged: bool
    updated_count: int
    flaggedClaimIds: list[str] = Field(default_factory=list)


class FollowUpRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=1000)
    run_id: str | None = Field(
        default=None,
        validation_alias=AliasChoices("run_id", "runId"),
    )


class FollowUpResponse(BaseModel):
    id: str
    question: str
    answer: str
    sufficient_evidence: bool
    traceNote: str
    sourceIds: list[str] = Field(default_factory=list)
    citations: list[CitationDetailResponse] = Field(default_factory=list)
    created_at: datetime


class ResearchReportResponse(BaseModel):
    id: str
    run_id: str
    session_id: str
    subject: str
    stats: dict[str, Any]
    summaryClaims: list[dict[str, Any]]
    topicFrequency: list[dict[str, Any]]
    heatmap: list[dict[str, Any]]
    predictedQuestions: list[dict[str, Any]]
    conflicts: list[dict[str, Any]]
    openQuestions: list[dict[str, Any]]
    sourceCounts: dict[str, int]
    sourcesCatalog: dict[str, Any]
    followUps: list[dict[str, Any]] = Field(default_factory=list)
    citations: list[CitationDetailResponse] = Field(default_factory=list)
    flaggedClaimIds: list[str] = Field(default_factory=list)
    created_at: datetime


# --- Phase 4: Learn, Flashcards, Quizzes, Short Notes, Study Plan, Viva & Progress ---


class SessionUpdateRequest(BaseModel):
    subject: str | None = Field(default=None, max_length=200)
    exam_date: str | None = Field(
        default=None, validation_alias=AliasChoices("exam_date", "examDate")
    )
    days_to_exam: int | None = Field(
        default=None, ge=1, le=3650, validation_alias=AliasChoices("days_to_exam", "daysToExam")
    )
    study_hours_per_day: float | None = Field(
        default=None,
        ge=0.5,
        le=24.0,
        validation_alias=AliasChoices("study_hours_per_day", "studyHoursPerDay"),
    )
    topic_prompt: str | None = Field(
        default=None, validation_alias=AliasChoices("topic_prompt", "topicPrompt")
    )
    language: str | None = Field(default=None, max_length=32)
    selected_outputs: list[str] | None = Field(
        default=None,
        validation_alias=AliasChoices("selected_outputs", "selectedOutputs"),
    )


class LearnExplainRequest(BaseModel):
    session_id: str = Field(..., validation_alias=AliasChoices("session_id", "sessionId"))
    concept: str = Field(..., min_length=1, max_length=200)
    mode: Literal["simple", "detailed", "exam", "real_world"] = "simple"
    level: Literal["beginner", "intermediate", "advanced"] = "intermediate"


class LearnExplainResponse(BaseModel):
    id: str
    subject: str
    unit: str
    title: str
    mode: str
    level: str
    examLink: str
    oneLine: str
    detailedExplanation: str
    realWorldExample: dict[str, Any] | None = None
    sourceMode: str = "files"
    applications: list[dict[str, Any]]
    checkYourself: dict[str, Any]
    citations: list[CitationDetailResponse] = Field(default_factory=list)
    sourcesCatalog: dict[str, Any] = Field(default_factory=dict)
    ai_generated: bool = False


class LearnCheckRequest(BaseModel):
    session_id: str = Field(..., validation_alias=AliasChoices("session_id", "sessionId"))
    concept: str = Field(..., min_length=1, max_length=200)
    question: str = Field(..., min_length=1, max_length=1000)
    selected_answer: str = Field(
        ..., min_length=1, max_length=1000, validation_alias=AliasChoices("selected_answer", "selectedAnswer")
    )
    correct_answer: str = Field(
        ..., min_length=1, max_length=1000, validation_alias=AliasChoices("correct_answer", "correctAnswer")
    )
    confidence_pct: int = Field(
        default=75, ge=0, le=100, validation_alias=AliasChoices("confidence_pct", "confidencePct")
    )
    explanation_hint: str | None = Field(
        default=None, validation_alias=AliasChoices("explanation_hint", "explanationHint")
    )
    study_minutes: int = Field(default=5, ge=0, le=240)


class LearnCheckResponse(BaseModel):
    attempt_id: str
    is_correct: bool
    studentAnswer: str
    errorType: str | None = None
    why: str
    fix: str
    pattern: str
    confidenceNote: str
    forgottenCount: int = 0


class FlashcardGenerateRequest(BaseModel):
    topic: str | None = Field(default=None, max_length=200)
    count: int = Field(default=6, ge=1, le=20)


class FlashcardResponse(BaseModel):
    id: str
    session_id: str
    topic: str
    front_question: str
    back_answer: str
    status: str
    review_count: int
    source_chunk_id: str | None = None
    source_title: str | None = None
    snippet: str | None = None


class FlashcardUpdateRequest(BaseModel):
    status: Literal["new", "known", "needs_revision"]


class QuizGenerateRequest(BaseModel):
    topic: str | None = Field(default=None, max_length=200)
    count: int = Field(default=4, ge=1, le=15)
    difficulty: Literal["easy", "medium", "hard"] = "medium"


class QuizQuestionItem(BaseModel):
    id: str
    topic: str
    format: Literal["mcq", "true_false", "short_answer"] = "mcq"
    difficulty: str = "medium"
    question: str
    options: list[str] = Field(default_factory=list)
    correct_answer: str
    explanation: str
    source_chunk_id: str | None = None
    source_title: str | None = None


class NotesGenerateRequest(BaseModel):
    topic: str | None = Field(default=None, max_length=200)


class LearningNoteCreateRequest(BaseModel):
    topic: str = Field(..., min_length=1, max_length=200)
    subtopic: str = Field(default="", max_length=200)
    title: str = Field(..., min_length=1, max_length=255)
    summary: str = Field(..., min_length=1, max_length=5000)
    formulas: list[str] = Field(default_factory=list)
    examples: list[str] = Field(default_factory=list)


class LearningNoteUpdateRequest(BaseModel):
    topic: str | None = Field(default=None, min_length=1, max_length=200)
    subtopic: str | None = Field(default=None, max_length=200)
    title: str | None = Field(default=None, min_length=1, max_length=255)
    summary: str | None = Field(default=None, min_length=1, max_length=5000)
    formulas: list[str] | None = None
    examples: list[str] | None = None


class LearningNoteResponse(BaseModel):
    id: str
    session_id: str
    topic: str
    subtopic: str
    title: str
    summary: str
    formulas: list[str] = Field(default_factory=list)
    examples: list[str] = Field(default_factory=list)
    citations: list[dict[str, Any]] = Field(default_factory=list)
    created_at: datetime


class StudyPlanGenerateRequest(BaseModel):
    approved: bool = False
    study_hours_per_day: float | None = Field(
        default=None,
        ge=0.5,
        le=24.0,
        validation_alias=AliasChoices("study_hours_per_day", "studyHoursPerDay"),
    )
    days_to_exam: int | None = Field(
        default=None, ge=1, le=365, validation_alias=AliasChoices("days_to_exam", "daysToExam")
    )


class StudyTaskUpdateRequest(BaseModel):
    done: bool | None = None
    topic: str | None = Field(default=None, max_length=200)
    hours: float | None = Field(default=None, ge=0.25, le=12.0)
    priority: Literal["high", "medium", "low"] | None = None


class StudyTaskResponse(BaseModel):
    id: str
    day_label: str
    day_date: str | None = None
    day_goal: str
    is_today: bool
    topic: str
    hours: float
    priority: str
    task_type: str
    done: bool


class StudyPlanResponse(BaseModel):
    id: str
    session_id: str
    daysToExam: int
    dailyHours: float
    totalTasksCount: int
    completedTasksCount: int
    readiness: dict[str, Any]
    days: list[dict[str, Any]]
    focusNext: list[dict[str, Any]]
    reviewToday: list[dict[str, Any]]


class VivaQuestionRequest(BaseModel):
    session_id: str = Field(..., validation_alias=AliasChoices("session_id", "sessionId"))
    topic: str | None = Field(default=None, max_length=200)
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    count: int = Field(default=5, ge=1, le=10)
    reset: bool = False


class VivaEvaluateRequest(BaseModel):
    viva_session_id: str = Field(..., validation_alias=AliasChoices("viva_session_id", "vivaSessionId"))
    question_index: int = Field(..., ge=0, validation_alias=AliasChoices("question_index", "questionIndex"))
    answer_text: str = Field(..., min_length=1, max_length=4000, validation_alias=AliasChoices("answer_text", "answerText"))
    confidence_pct: int = Field(default=75, ge=0, le=100, validation_alias=AliasChoices("confidence_pct", "confidencePct"))


class VivaSessionResponse(BaseModel):
    viva_session_id: str
    session_id: str
    status: str
    current_index: int
    total_questions: int
    average_score: float | None = None
    questions: list[dict[str, Any]]
    attempts: list[dict[str, Any]]
    summary: dict[str, Any] | None = None


class ProgressResponse(BaseModel):
    session_id: str
    has_sufficient_data: bool
    readiness: dict[str, Any]
    topicsMastered: list[dict[str, Any]]
    totalTopicsCount: int
    repeatedlyForgotten: list[dict[str, Any]]
    mistakes: dict[str, Any]
    quizPerformance: list[dict[str, Any]]
    timeSpent: dict[str, Any]
    confidenceVsPerformance: dict[str, Any]
    recommendations: list[str] = Field(default_factory=list)
    focusNext: list[str] = Field(default_factory=list)



