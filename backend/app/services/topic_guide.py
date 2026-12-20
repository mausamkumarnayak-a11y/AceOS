"""Decode conversational study prompts and build clearly-labelled AI study guides.

A study guide is stored as a normal Document (kind="topic", title "Study Guide: <topic>")
so it can be cited like any other source. It is used in two situations:

1. The session has no files at all (topic-only study).
2. The student asks about a topic that none of their uploaded files cover
   ("general-knowledge mode"). The guide is built per topic and cached in the session.

Guides come from a trusted reference (Wikipedia summary) and/or the AI model. They are never
presented as the student's own files: the document title and meta_label say what they are.
"""

from __future__ import annotations

from urllib.parse import quote
import re
import threading
import time
import httpx
from sqlalchemy.orm import Session

from ..config import Settings
from ..models import Document, DocumentChunk, StudySession
from .ai_client import AIClientError, ask_ai_json
from .chunker import chunk_segments
from .extractors.base import ExtractedSegment
from .extractors.url_extractor import validate_external_url

GUIDE_TITLE_PREFIX = "Study Guide: "

_INTENT_PREFIX_RE = re.compile(
    r"^(?:please\s+|can you\s+|could you\s+)?"
    r"(?:i\s+(?:want|need|would like)\s+to\s+(?:learn|study|understand|master|revise|prepare(?:\s+for)?)|"
    r"(?:teach|help)\s+me(?:\s+(?:learn|understand|with))?|"
    r"(?:explain|summarize|research|cover|learn|study|prepare(?:\s+for)?)\s+(?:about\s+)?)"
    r"\s*",
    re.IGNORECASE,
)

# One lock per (session, topic) so parallel requests (explain + flashcards) build a guide once.
_LOCKS_GUARD = threading.Lock()
_GUIDE_LOCKS: dict[tuple[str, str], threading.Lock] = {}
# Remember recent failures briefly so a broken AI/Wikipedia call is not retried on every click.
_FAILED_UNTIL: dict[tuple[str, str], float] = {}
_FAILURE_COOLDOWN_SECONDS = 45.0


def decode_topic_intent(topic_prompt: str | None, subject: str | None = None) -> str:
    """Extract clean core study topic from conversational input like 'I want to learn python'."""
    raw = (topic_prompt or "").strip()
    if raw:
        cleaned = _INTENT_PREFIX_RE.sub("", raw).strip(" .?!,;:-")
        if cleaned:
            if cleaned == cleaned.lower():
                cleaned = cleaned.title()
            return cleaned[:120]
    subj = (subject or "").strip()
    return subj[:120] if subj else "Core Concepts"


def guide_title_for(decoded_topic: str) -> str:
    return f"{GUIDE_TITLE_PREFIX}{decoded_topic}"[:255]


def _deterministic_topic_units(topic: str) -> list[dict[str, str]]:
    """Subject-neutral outline used only for empty sessions when no AI/reference is available."""
    return [
        {
            "unit": f"Unit 1: Overview of {topic}",
            "content": (
                f"Unit 1: Overview of {topic}\n"
                f"Key terms, definitions and the big picture of {topic}. "
                f"Write a short summary in your own words to check your understanding."
            ),
        },
        {
            "unit": f"Unit 2: Main ideas in {topic}",
            "content": (
                f"Unit 2: Main ideas in {topic}\n"
                f"The central concepts, processes and relationships in {topic}. "
                f"Q1 (8 marks): Explain the main ideas of {topic} with an example."
            ),
        },
        {
            "unit": f"Unit 3: Examples and applications of {topic}",
            "content": (
                f"Unit 3: Examples and applications of {topic}\n"
                f"Worked examples, case studies and real situations involving {topic}. "
                f"Q2 (10 marks): Discuss an example that shows how {topic} works in practice."
            ),
        },
        {
            "unit": f"Unit 4: Common mistakes and exam questions on {topic}",
            "content": (
                f"Unit 4: Common mistakes and exam questions on {topic}\n"
                f"Frequent misunderstandings and typical exam questions about {topic}. "
                f"Q3 (10 marks): Compare two key aspects of {topic} and justify your answer."
            ),
        },
    ]


def _fetch_trusted_topic_reference(topic: str) -> tuple[str | None, str | None]:
    """Fetch a concise trusted educational summary (Wikipedia REST API) with SSRF guard."""
    slug = quote(topic.strip().replace(" ", "_"), safe="_-")
    if not slug:
        return None, None
    summary_url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{slug}"
    try:
        validate_external_url(summary_url)
        with httpx.Client(
            timeout=4.0,
            follow_redirects=True,
            headers={"User-Agent": "AceOS-Educational-Fetcher/1.0"},
        ) as client:
            resp = client.get(summary_url)
            if resp.status_code != 200:
                return None, None
            payload = resp.json()
            if payload.get("type") == "disambiguation":
                return None, None
            extract = (payload.get("extract") or "").strip()
            page_url = (
                (payload.get("content_urls") or {}).get("desktop", {}).get("page")
                or f"https://en.wikipedia.org/wiki/{slug}"
            )
            if extract:
                return extract[:2500], page_url
    except Exception:
        return None, None
    return None, None


def _create_topic_guide(
    db: Session,
    session: StudySession,
    settings: Settings,
    decoded_topic: str,
    student_prompt: str,
    *,
    allow_generic_fallback: bool,
) -> Document | None:
    """Build and store a "Study Guide" document. Returns None if nothing real could be built."""
    trusted_extract, trusted_url = _fetch_trusted_topic_reference(decoded_topic)

    units: list[dict[str, str]] = []
    ai_used = False
    if settings.nvidia_api_key:
        sys_prompt = (
            "You are AceOS Curriculum Designer. Decode the student's study goal into 4 to 5 "
            "concise, structured study units that teach the actual subject matter (definitions, "
            "mechanisms, formulas/syntax, and exam questions). Only state facts you are confident "
            "are accurate; leave out anything uncertain. "
            "Never generate trivia about authors or metadata. "
            "Return strict JSON: {decoded_topic: string, units: [{title: string, summary: string, "
            "key_points: [strings], sample_question: string}]}."
        )
        user_prompt = (
            f"Subject: {session.subject}\n"
            f"Student prompt: {student_prompt or session.subject}\n"
            f"Decoded topic: {decoded_topic}"
            + (f"\nTrusted Reference Extract:\n{trusted_extract[:1400]}" if trusted_extract else "")
        )
        try:
            res = ask_ai_json(sys_prompt, user_prompt, settings=settings, max_tokens=1400)
            raw_units = res.get("units", [])
            if isinstance(raw_units, list):
                for idx, u in enumerate(raw_units[:5], start=1):
                    if not isinstance(u, dict):
                        continue
                    title = str(u.get("title") or f"Topic {idx}").strip()
                    summary = str(u.get("summary") or "").strip()
                    kps = [str(k).strip() for k in u.get("key_points", [])[:4] if str(k).strip()]
                    sq = str(u.get("sample_question") or "").strip()
                    if title and (summary or kps):
                        lines = [f"Unit {idx}: {title}"]
                        if summary:
                            lines.append(summary)
                        if kps:
                            lines.append("Key points: " + "; ".join(kps))
                        if sq:
                            lines.append(f"Q{idx} (8 marks): {sq}")
                        units.append({"unit": f"Unit {idx}: {title}", "content": "\n".join(lines)})
            if units:
                ai_used = True
        except AIClientError:
            pass

    if not units:
        if trusted_extract:
            if allow_generic_fallback:
                units = _deterministic_topic_units(decoded_topic)
                units.insert(
                    0,
                    {
                        "unit": f"Unit 0: Overview of {decoded_topic}",
                        "content": f"Unit 0: Overview of {decoded_topic}\n{trusted_extract}",
                    },
                )
            else:
                units = [
                    {
                        "unit": f"Unit 1: Overview of {decoded_topic}",
                        "content": f"Unit 1: Overview of {decoded_topic}\n{trusted_extract}",
                    }
                ]
        elif allow_generic_fallback:
            units = _deterministic_topic_units(decoded_topic)
        else:
            # Nothing real to teach from: better to say so than to invent filler.
            return None

    segments = [
        ExtractedSegment(text=u["content"], page_number=idx, unit_label=u["unit"])
        for idx, u in enumerate(units, start=1)
    ]
    doc_title = guide_title_for(decoded_topic)
    chunks = chunk_segments(
        segments=segments,
        kind="topic",
        title=doc_title,
        paper_year=None,
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
    )

    meta_label = (
        "AI study guide (Wikipedia + AI) - not from your files"
        if trusted_url and ai_used
        else "AI study guide (Wikipedia) - not from your files"
        if trusted_url
        else "AI study guide - not from your files"
    )
    doc = Document(
        session_id=session.id,
        kind="topic",
        title=doc_title,
        mime_type="text/plain",
        url=trusted_url,
        meta_label=meta_label,
        page_count=len(segments),
        extraction_status="completed",
        extraction_note=(
            "Built from a trusted reference plus AI for your topic. Not taken from your uploaded files."
            if trusted_url and ai_used
            else "Built from a trusted reference for your topic. Not taken from your uploaded files."
            if trusted_url
            else "Written by AI from your topic. Not taken from your uploaded files."
            if ai_used
            else "Basic outline for your topic (no AI or reference was available)."
        ),
    )
    db.add(doc)
    db.flush()

    for item in chunks:
        db.add(
            DocumentChunk(
                document_id=doc.id,
                chunk_code=item.chunk_code,
                page_number=item.page_number,
                question_number=item.question_number,
                marks=item.marks,
                chunk_order=item.chunk_order,
                content=item.content,
            )
        )
    db.commit()
    db.refresh(doc)
    return doc


def _lock_for(key: tuple[str, str]) -> threading.Lock:
    with _LOCKS_GUARD:
        lock = _GUIDE_LOCKS.get(key)
        if lock is None:
            if len(_GUIDE_LOCKS) > 256:
                _GUIDE_LOCKS.clear()
            lock = _GUIDE_LOCKS[key] = threading.Lock()
        return lock


def ensure_topic_guide_chunks(
    db: Session,
    session: StudySession,
    settings: Settings,
) -> Document | None:
    """When a session has 0 documents, decode topic_prompt/subject into study-guide chunks."""
    existing_count = db.query(Document).filter(Document.session_id == session.id).count()
    if existing_count > 0:
        return None

    decoded_topic = decode_topic_intent(session.topic_prompt, session.subject)
    if session.subject in {"", "Untitled Subject"} and decoded_topic:
        session.subject = decoded_topic.title() if decoded_topic.islower() else decoded_topic

    key = (session.id, guide_title_for(decoded_topic))
    with _lock_for(key):
        # Re-check inside the lock: another request may just have created it.
        if db.query(Document).filter(Document.session_id == session.id).count() > 0:
            return None
        return _create_topic_guide(
            db,
            session,
            settings,
            decoded_topic,
            session.topic_prompt or session.subject,
            allow_generic_fallback=True,
        )


def ensure_topic_guide_for(
    db: Session,
    session: StudySession,
    settings: Settings,
    topic: str,
) -> Document | None:
    """General-knowledge mode: return (building once if needed) the AI guide for a topic.

    Used when none of the student's uploaded files cover `topic`. Returns None when no real
    material could be built (no AI, no reference), so callers can say so honestly.
    """
    decoded_topic = decode_topic_intent(topic, session.subject)
    title = guide_title_for(decoded_topic)
    key = (session.id, title)

    def _existing() -> Document | None:
        return (
            db.query(Document)
            .filter(
                Document.session_id == session.id,
                Document.kind == "topic",
                Document.title == title,
            )
            .first()
        )

    found = _existing()
    if found:
        return found
    if _FAILED_UNTIL.get(key, 0.0) > time.monotonic():
        return None

    with _lock_for(key):
        found = _existing()
        if found:
            return found
        doc = _create_topic_guide(
            db,
            session,
            settings,
            decoded_topic,
            topic,
            allow_generic_fallback=False,
        )
        if doc is None:
            if len(_FAILED_UNTIL) > 256:
                _FAILED_UNTIL.clear()
            _FAILED_UNTIL[key] = time.monotonic() + _FAILURE_COOLDOWN_SECONDS
        return doc
