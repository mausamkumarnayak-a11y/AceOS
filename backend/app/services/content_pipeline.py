"""Unified Content-First Pipeline consumed by Learn, Flashcards, Quizzes, Notes, and Viva."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from sqlalchemy.orm import Session

from ..config import Settings
from ..models import StudySession
from .retrieval import (
    BROAD_FALLBACK_SCORE,
    KeywordRetriever,
    RetrievalFilters,
    RetrievedEvidence,
    keyword_coverage,
)
from .topic_guide import decode_topic_intent, ensure_topic_guide_chunks, ensure_topic_guide_for

MIN_TOPIC_COVERAGE = 0.5

_HEADING_RE = re.compile(r"^(?:Unit\s+\d+:|Slide\s+\d+:|#+\s*)(.+)$", re.IGNORECASE)
_DEF_RE = re.compile(r"\b(?:is defined as|refers to|means|is a|are)\b", re.IGNORECASE)


@dataclass
class StudyContentBundle:
    """Unified educational representation of extracted source material."""

    topic: str
    source_content: list[RetrievedEvidence] = field(default_factory=list)
    extracted_text: str = ""
    sections_and_topics: list[str] = field(default_factory=list)
    important_concepts: list[str] = field(default_factory=list)
    definitions: list[str] = field(default_factory=list)
    explanations: list[str] = field(default_factory=list)
    source_citations: list[dict] = field(default_factory=list)
    sources_catalog: dict[str, dict] = field(default_factory=dict)
    content_confidence: float = 0.0
    extraction_status: str = "empty"
    evidence_block: str = ""
    # "files" = from the student's uploads, "ai_guide" = AI/reference study guide, "none" = nothing found
    source_mode: str = "none"


def _build_citations_and_catalog(
    hits: list[RetrievedEvidence],
) -> tuple[dict[str, dict], list[dict]]:
    catalog: dict[str, dict] = {}
    citations: list[dict] = []
    for ev in hits:
        catalog[ev.chunk_id] = {
            "id": ev.chunk_id,
            "kind": ev.source_kind,
            "title": ev.source_title,
            "meta": f"Page {ev.page_number or 1}" + (f" · {ev.question_number}" if ev.question_number else ""),
            "year": ev.paper_year,
            "url": ev.url,
            "accessedAt": ev.accessed_at,
            "snippet": ev.snippet,
            "conflictNote": None,
        }
        citations.append(
            {
                "id": f"cit-{ev.chunk_id[:8]}",
                "claim_id": f"learn-{ev.chunk_id[:8]}",
                "claim_title": ev.source_title,
                "document_id": ev.document_id,
                "chunk_id": ev.chunk_id,
                "source_title": ev.source_title,
                "source_kind": ev.source_kind,
                "page_number": ev.page_number,
                "question_number": ev.question_number,
                "snippet": ev.snippet,
                "conflict_note": None,
                "flagged": False,
            }
        )
    return catalog, citations


def extract_study_content(
    db: Session,
    session: StudySession,
    topic: str,
    settings: Settings,
    *,
    top_k: int = 6,
    allow_broad: bool = True,
) -> StudyContentBundle:
    """Retrieve and structure educational content for any learning or viva feature."""
    ensure_topic_guide_chunks(db, session, settings)

    clean_topic = decode_topic_intent(topic, session.subject)
    subject_topic = decode_topic_intent(session.subject, session.subject)
    session_wide = not (topic or "").strip() or clean_topic.lower() == subject_topic.lower()
    retriever = KeywordRetriever()
    filters = RetrievalFilters(session_id=session.id)

    if session_wide:
        # "Study everything in this session": broad matching across the session's own sources.
        hits = retriever.retrieve(db, clean_topic, filters, top_k=top_k, allow_broad=allow_broad)
    else:
        # A specific topic must really match something. No filler chunks.
        candidates = retriever.retrieve(db, clean_topic, filters, top_k=top_k, allow_broad=False)
        hits = [
            ev
            for ev in candidates
            if ev.score != BROAD_FALLBACK_SCORE
            and keyword_coverage(clean_topic, ev.snippet, ev.source_title) >= MIN_TOPIC_COVERAGE
        ]
        if not hits:
            # General-knowledge mode: none of the uploaded files cover this topic.
            guide = ensure_topic_guide_for(db, session, settings, clean_topic)
            if guide is not None:
                hits = retriever.retrieve(
                    db,
                    clean_topic,
                    RetrievalFilters(session_id=session.id, document_ids=[guide.id]),
                    top_k=top_k,
                    allow_broad=True,
                )

    if not hits:
        return StudyContentBundle(
            topic=clean_topic,
            content_confidence=0.0,
            extraction_status="empty",
        )

    sections: list[str] = []
    concepts: list[str] = []
    definitions: list[str] = []
    explanations: list[str] = []
    evidence_lines: list[str] = []

    for ev in hits:
        evidence_lines.append(
            f"[{ev.chunk_id}] ({ev.source_title}, p.{ev.page_number or 1}): {ev.snippet[:340]}"
        )
        for line in ev.snippet.splitlines():
            s = line.strip()
            if not s:
                continue
            m = _HEADING_RE.match(s)
            if m:
                heading = m.group(1).strip()
                if heading and heading not in sections:
                    sections.append(heading[:100])
                if heading and heading not in concepts:
                    concepts.append(heading[:80])
            elif _DEF_RE.search(s) and 20 <= len(s) <= 240:
                if s not in definitions and len(definitions) < 6:
                    definitions.append(s)
            elif len(s) >= 35 and len(explanations) < 6:
                explanations.append(s[:260])

    if not concepts:
        concepts.append(clean_topic)

    catalog, citations = _build_citations_and_catalog(hits)
    avg_score = sum(min(1.0, max(0.25, ev.score)) for ev in hits) / len(hits)
    extracted_text = "\n\n".join(ev.snippet for ev in hits)

    return StudyContentBundle(
        topic=clean_topic,
        source_content=hits,
        extracted_text=extracted_text,
        sections_and_topics=sections[:8] or [clean_topic],
        important_concepts=concepts[:8],
        definitions=definitions,
        explanations=explanations,
        source_citations=citations,
        sources_catalog=catalog,
        content_confidence=round(avg_score, 2),
        extraction_status="completed",
        source_mode="ai_guide" if all(ev.source_kind == "topic" for ev in hits) else "files",
        evidence_block="\n".join(evidence_lines),
    )
