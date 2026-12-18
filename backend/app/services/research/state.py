"""Typed LangGraph state and structured agent output schemas."""

from typing import Any, TypedDict
from pydantic import BaseModel, Field


class PlanSubQuestion(BaseModel):
    id: str
    title: str
    status: str = "Pending"


class PlannerOutput(BaseModel):
    goal: str
    plan: list[PlanSubQuestion]
    missing_info_question: str | None = None
    missing_document_id: str | None = None
    estimated_steps: int = 8


class ExtractedConcept(BaseModel):
    topic: str
    summary: str
    chunk_ids: list[str] = Field(default_factory=list)


class DocumentFindingsOutput(BaseModel):
    concepts: list[ExtractedConcept] = Field(default_factory=list)
    ai_used: bool = False
    ai_note: str | None = None


class SyllabusTopicItem(BaseModel):
    topic: str
    subtopics: list[str] = Field(default_factory=list)
    covered_in_materials: bool = False
    appeared_in_papers: bool = False
    supporting_chunk_ids: list[str] = Field(default_factory=list)


class SyllabusAnalysisOutput(BaseModel):
    topics: list[SyllabusTopicItem] = Field(default_factory=list)
    insufficient_coverage_topics: list[str] = Field(default_factory=list)
    unlisted_paper_topics: list[str] = Field(default_factory=list)


class TopicFrequencyItem(BaseModel):
    topic: str
    papers_count: int
    total_papers: int
    years: list[int] = Field(default_factory=list)
    total_marks: int = 0
    question_types: list[str] = Field(default_factory=list)
    score: int = 0
    category: str = "Insufficient data"  # High | Medium | Low | Insufficient data
    syllabus_covered: bool = False


class PatternAnalysisOutput(BaseModel):
    papers_analysed: int
    questions_read: int
    insufficient_historical_data: bool
    trend_note: str
    topics: list[TopicFrequencyItem] = Field(default_factory=list)


class PredictedQuestionItem(BaseModel):
    id: str
    question: str
    topic: str
    subtopic: str = ""
    suggested_marks: int | None = None
    confidence_score: int
    confidence: str  # High | Medium | Low
    is_estimate: bool = True
    disclaimer: str = (
        "Estimated practice question based on uploaded evidence; not guaranteed on the exam."
    )
    reason: str
    citation_label: str
    chunk_ids: list[str] = Field(default_factory=list)


class VerificationConflict(BaseModel):
    id: str
    text: str
    chunk_ids: list[str] = Field(default_factory=list)


class VerifiedClaim(BaseModel):
    id: str
    text: str
    claim_title: str
    source_kind: str = "verified_evidence"  # verified_evidence | ai_synthesis
    chunk_ids: list[str] = Field(default_factory=list)


class ResearchState(TypedDict, total=False):
    run_id: str
    session_id: str
    device_id: str
    subject: str
    topic_prompt: str
    goal: str

    # Plan & human-in-the-loop state
    plan: list[dict[str, Any]]
    approval_status: str  # pending | approved | rejected
    approval_reason: str | None
    ask_user: dict[str, Any] | None
    cancelled: bool

    # Agent outputs
    retrieved_evidence: list[dict[str, Any]]
    document_findings: dict[str, Any]
    syllabus_analysis: dict[str, Any]
    pattern_analysis: dict[str, Any]
    predictions: list[dict[str, Any]]
    verified_claims: list[dict[str, Any]]
    conflicts: list[dict[str, Any]]
    open_questions: list[dict[str, Any]]
    report_id: str | None
    errors: list[str]
