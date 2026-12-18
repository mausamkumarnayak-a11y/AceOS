"""Syllabus Analysis Agent: maps syllabus topics against past papers and study materials."""

import re
from sqlalchemy.orm import Session

from ...config import Settings
from ...models import Document, DocumentChunk
from ..topic_guide import decode_topic_intent
from .events import emit_run_event, is_run_cancelled, update_step_statuses
from .state import ResearchState, SyllabusAnalysisOutput, SyllabusTopicItem


def _extract_syllabus_topics_from_chunks(chunks: list[DocumentChunk]) -> list[SyllabusTopicItem]:
    topics: list[SyllabusTopicItem] = []
    seen: set[str] = set()

    for ch in chunks:
        raw_lines: list[str] = []
        for line in ch.content.splitlines():
            # Also split inline "Unit 1: ... Unit 2: ..." extracted on a single PDF line
            parts = re.split(
                r"(?=(?:^|\s)(?:unit|module|chapter|topic)\s*\d+\s*[:\-–])",
                line,
                flags=re.IGNORECASE,
            )
            raw_lines.extend(p.strip() for p in parts if p.strip())

        for line in raw_lines:
            clean = line.strip()
            if not clean:
                continue
            # Match patterns like "Unit 1: Arrays, Stacks" or "Module 2 - Trees: AVL, BST"
            unit_match = re.match(
                r"^(?:unit|module|chapter|topic)\s*\d*\s*[:\-–]\s*(.+)$",
                clean,
                re.IGNORECASE,
            )
            if unit_match:
                rhs = unit_match.group(1).strip()
                parts = [p.strip(" .;") for p in re.split(r"[,;]", rhs) if p.strip(" .;")]
                main_topic = parts[0][:80] if parts else rhs[:80]
                subtopics = parts[1:5]
            elif len(clean) <= 80 and not re.match(r"^Q\.?\d+", clean, re.IGNORECASE):
                main_topic = clean.strip(" .:-")
                subtopics = []
            else:
                continue

            key = main_topic.lower()
            if key and key not in seen:
                seen.add(key)
                topics.append(
                    SyllabusTopicItem(
                        topic=main_topic,
                        subtopics=subtopics,
                        covered_in_materials=True,
                        supporting_chunk_ids=[ch.id],
                    )
                )
    return topics


def run_syllabus_analyzer_agent(
    state: ResearchState,
    db: Session,
    _settings: Settings,
) -> dict:
    run_id = state["run_id"]
    session_id = state["session_id"]
    if is_run_cancelled(db, run_id):
        return {"cancelled": True}

    plan = list(state.get("plan") or [])
    if len(plan) > 1:
        plan = update_step_statuses(db, run_id=run_id, plan_steps=plan, step_index=1, new_status="Running")

    emit_run_event(
        db,
        run_id=run_id,
        event_type="agent_started",
        agent_name="SyllabusAnalyzer",
        status="Running",
        description="Mapping syllabus units against uploaded papers and study materials.",
        current_step=4,
    )

    syllabus_rows = (
        db.query(DocumentChunk, Document)
        .join(Document, DocumentChunk.document_id == Document.id)
        .filter(Document.session_id == session_id, Document.kind.in_(["syllabus", "topic"]))
        .order_by(DocumentChunk.chunk_order.asc())
        .all()
    )
    syllabus_chunks = [ch for ch, _ in syllabus_rows]

    other_rows = (
        db.query(DocumentChunk, Document)
        .join(Document, DocumentChunk.document_id == Document.id)
        .filter(Document.session_id == session_id, ~Document.kind.in_(["syllabus", "topic"]))
        .all()
    )
    paper_chunks = [(ch, d) for ch, d in other_rows if d.kind == "paper"]
    material_chunks = [(ch, d) for ch, d in other_rows if d.kind != "paper"]

    topics = _extract_syllabus_topics_from_chunks(syllabus_chunks)

    # Fallback if no explicit syllabus PDF was uploaded: derive clean topic candidates from prompt/materials
    if not topics and state.get("topic_prompt"):
        cleaned_prompt = decode_topic_intent(state.get("topic_prompt"), state.get("subject"))
        raw_parts = [
            p.strip(" .")
            for p in re.split(r"[,;\n]", cleaned_prompt)
            if len(p.strip()) >= 2
        ]
        for p in raw_parts[:6]:
            topics.append(SyllabusTopicItem(topic=p[:80], covered_in_materials=bool(other_rows)))

    insufficient_coverage: list[str] = []
    for item in topics:
        kw = item.topic.lower()
        terms = [t for t in re.findall(r"[a-z0-9]+", kw) if len(t) > 2]
        if not terms:
            terms = [kw]

        matched_papers = [
            ch for ch, _ in paper_chunks if any(t in ch.content.lower() for t in terms)
        ]
        matched_materials = [
            ch for ch, _ in material_chunks if any(t in ch.content.lower() for t in terms)
        ]
        item.appeared_in_papers = len(matched_papers) > 0
        item.covered_in_materials = bool(syllabus_chunks or matched_materials or matched_papers)
        for ch in (matched_papers + matched_materials)[:4]:
            if ch.id not in item.supporting_chunk_ids:
                item.supporting_chunk_ids.append(ch.id)

        if not matched_papers and not matched_materials:
            insufficient_coverage.append(item.topic)

    # Detect paper topics not listed in syllabus
    unlisted_topics: list[str] = []
    if syllabus_chunks and paper_chunks:
        syl_text = " ".join(c.content.lower() for c in syllabus_chunks)
        for ch, doc in paper_chunks:
            if ch.question_number:
                # Look for key capitalized/domain nouns in question not found in syllabus
                words = [
                    w.lower()
                    for w in re.findall(r"[A-Za-z]{5,}", ch.content)
                    if w.lower() not in {"explain", "compare", "write", "marks", "example", "suitable", "analyse", "question", "discuss", "define"}
                ]
                if words and not any(w in syl_text for w in words[:4]):
                    label = f"{doc.title} {ch.question_number}: {words[0]}"
                    if label not in unlisted_topics:
                        unlisted_topics.append(label)

    analysis = SyllabusAnalysisOutput(
        topics=topics,
        insufficient_coverage_topics=insufficient_coverage,
        unlisted_paper_topics=unlisted_topics,
    )

    emit_run_event(
        db,
        run_id=run_id,
        event_type="analysis_completed",
        agent_name="SyllabusAnalyzer",
        status="OK",
        description=(
            f"Mapped {len(topics)} syllabus topic(s); flagged {len(insufficient_coverage)} "
            f"low-coverage topic(s) and {len(unlisted_topics)} unlisted paper topic(s)."
        ),
        metadata={
            "syllabus_topics": len(topics),
            "insufficient_coverage": insufficient_coverage,
            "unlisted_paper_topics": unlisted_topics,
        },
        current_step=5,
    )

    if len(plan) > 1:
        plan = update_step_statuses(db, run_id=run_id, plan_steps=plan, step_index=1, new_status="Done")
    return {
        "plan": plan,
        "syllabus_analysis": analysis.model_dump(),
    }
