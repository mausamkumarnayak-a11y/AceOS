"""Decode conversational study prompts and generate structured topic-guide chunks when no files are uploaded."""

from __future__ import annotations

from urllib.parse import quote
import re
import httpx
from sqlalchemy.orm import Session

from ..config import Settings
from ..models import Document, DocumentChunk, StudySession
from .ai_client import AIClientError, ask_ai_json
from .chunker import chunk_segments
from .extractors.base import ExtractedSegment
from .extractors.url_extractor import validate_external_url

_INTENT_PREFIX_RE = re.compile(
    r"^(?:please\s+|can you\s+|could you\s+)?"
    r"(?:i\s+(?:want|need|would like)\s+to\s+(?:learn|study|understand|master|revise|prepare(?:\s+for)?)|"
    r"(?:teach|help)\s+me(?:\s+(?:learn|understand|with))?|"
    r"(?:explain|summarize|research|cover|learn|study|prepare(?:\s+for)?)\s+(?:about\s+)?)"
    r"\s*",
    re.IGNORECASE,
)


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


def _deterministic_topic_units(topic: str) -> list[dict[str, str]]:
    return [
        {
            "unit": f"Unit 1: Fundamentals of {topic}",
            "content": (
                f"Unit 1: Fundamentals of {topic}\n"
                f"Core definitions, syntax/building blocks, and foundational principles of {topic}. "
                f"Practice writing or tracing basic examples to verify understanding."
            ),
        },
        {
            "unit": f"Unit 2: Core Mechanics & Control Structures in {topic}",
            "content": (
                f"Unit 2: Core Mechanics & Control Structures in {topic}\n"
                f"Key operational rules, branching, iteration, and modular composition in {topic}. "
                f"Q1 (8 marks): Explain core control structures and modular design in {topic} with an example."
            ),
        },
        {
            "unit": f"Unit 3: Data Handling & Problem Solving in {topic}",
            "content": (
                f"Unit 3: Data Handling & Problem Solving in {topic}\n"
                f"Standard patterns, data organization, and common edge cases in {topic}. "
                f"Q2 (10 marks): Compare primary data structures or patterns used in {topic}."
            ),
        },
        {
            "unit": f"Unit 4: Applied Practice & Common Pitfalls in {topic}",
            "content": (
                f"Unit 4: Applied Practice & Common Pitfalls in {topic}\n"
                f"Real-world applications, debugging strategies, and frequent exam mistakes in {topic}. "
                f"Q3 (10 marks): Solve a practical problem in {topic} and analyze potential edge cases."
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


def ensure_topic_guide_chunks(
    db: Session,
    session: StudySession,
    settings: Settings,
) -> Document | None:
    """When a session has 0 documents, decode topic_prompt/subject into grounded study-guide chunks."""
    existing_count = db.query(Document).filter(Document.session_id == session.id).count()
    if existing_count > 0:
        return None

    decoded_topic = decode_topic_intent(session.topic_prompt, session.subject)
    if session.subject in {"", "Untitled Subject"} and decoded_topic:
        session.subject = decoded_topic.title() if decoded_topic.islower() else decoded_topic

    trusted_extract, trusted_url = _fetch_trusted_topic_reference(decoded_topic)

    units: list[dict[str, str]] = []
    ai_used = False
    if settings.nvidia_api_key:
        sys_prompt = (
            "You are AceOS Curriculum Designer. Decode the student's study goal into 4 to 5 "
            "concise, structured study units that teach the actual subject matter (definitions, "
            "mechanisms, formulas/syntax, and exam questions). Never generate trivia about authors or metadata. "
            "Return strict JSON: {decoded_topic: string, units: [{title: string, summary: string, "
            "key_points: [strings], sample_question: string}]}."
        )
        user_prompt = (
            f"Subject: {session.subject}\n"
            f"Student prompt: {session.topic_prompt or session.subject}\n"
            f"Decoded topic: {decoded_topic}"
            + (f"\nTrusted Reference Extract:\n{trusted_extract[:1400]}" if trusted_extract else "")
        )
        try:
            res = ask_ai_json(sys_prompt, user_prompt, settings=settings, max_tokens=900)
            if isinstance(res.get("decoded_topic"), str) and res["decoded_topic"].strip():
                decoded_topic = res["decoded_topic"].strip()[:120]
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
        units = _deterministic_topic_units(decoded_topic)
        if trusted_extract:
            units.insert(
                0,
                {
                    "unit": f"Unit 0: Overview of {decoded_topic}",
                    "content": f"Unit 0: Overview of {decoded_topic}\n{trusted_extract}",
                },
            )

    segments = [
        ExtractedSegment(text=u["content"], page_number=idx, unit_label=u["unit"])
        for idx, u in enumerate(units, start=1)
    ]
    doc_title = f"Study Guide: {decoded_topic}"[:255]
    chunks = chunk_segments(
        segments=segments,
        kind="topic",
        title=doc_title,
        paper_year=None,
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
    )

    meta_label = (
        "Trusted educational source + AI synthesis"
        if trusted_url and ai_used
        else "Trusted educational source (Wikipedia)"
        if trusted_url
        else "Decoded study guide"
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
            "Synthesized from trusted reference + AI curriculum for your topic."
            if trusted_url and ai_used
            else "Grounded in trusted educational reference for your topic."
            if trusted_url
            else "AI-generated curriculum from your topic prompt (no files uploaded)."
            if ai_used
            else "Structured curriculum decoded from your topic prompt."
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
