"""Report Generation Agent: consolidates verified findings into ResearchReport + SourceCitation rows."""

from sqlalchemy.orm import Session

from ...config import Settings
from ...models import (
    Document,
    DocumentChunk,
    ResearchReport,
    ResearchRun,
    SourceCitation,
    StudySession,
)
from .events import append_audit_log, emit_run_event, is_run_cancelled
from .state import ResearchState

KIND_LABELS = {
    "paper": "Uploaded paper",
    "syllabus": "Syllabus",
    "web": "Web page",
    "kb": "Knowledge base",
    "note": "Study notes",
    "image": "Image",
    "audio": "Audio",
    "video": "Video",
}


def run_reporter_agent(
    state: ResearchState,
    db: Session,
    _settings: Settings,
) -> dict:
    run_id = state["run_id"]
    session_id = state["session_id"]
    if is_run_cancelled(db, run_id):
        return {"cancelled": True}

    session = db.get(StudySession, session_id)
    subject = (session.subject if session else state.get("subject")) or "Study Subject"

    docs = db.query(Document).filter(Document.session_id == session_id).all()
    chunks = (
        db.query(DocumentChunk, Document)
        .join(Document, DocumentChunk.document_id == Document.id)
        .filter(Document.session_id == session_id)
        .all()
    )
    chunk_map = {ch.id: (ch, doc) for ch, doc in chunks}

    pattern = state.get("pattern_analysis") or {}
    topics = pattern.get("topics", [])
    verified_claims = state.get("verified_claims") or []
    predictions = state.get("predictions") or []
    conflicts = state.get("conflicts") or []
    open_questions = state.get("open_questions") or []

    # Build sourcesCatalog keyed by chunk_id (or doc_id) so SourcesDrawer shows verbatim snippets
    sources_catalog: dict[str, dict] = {}
    citations_to_create: list[SourceCitation] = []

    def _register_source(claim_id: str, claim_title: str, chunk_ids: list[str], conflict_note: str | None = None) -> list[str]:
        src_keys: list[str] = []
        for cid in chunk_ids:
            if cid not in chunk_map:
                continue
            ch, doc = chunk_map[cid]
            loc_parts = []
            if ch.page_number:
                loc_parts.append(f"Page {ch.page_number}")
            if ch.question_number:
                loc_parts.append(f"Question {ch.question_number}")
            if ch.marks:
                loc_parts.append(f"({ch.marks} marks)")
            location = ", ".join(loc_parts) or doc.meta_label or "Excerpt"
            accessed_str = doc.accessed_at.strftime("%b %d, %Y") if doc.accessed_at else None

            sources_catalog[cid] = {
                "id": cid,
                "kind": doc.kind,
                "kindLabel": KIND_LABELS.get(doc.kind, "Source"),
                "title": doc.title,
                "location": accessed_str and f"Accessed {accessed_str}" or location,
                "url": doc.url,
                "accessedAt": accessed_str,
                "snippet": ch.content,
                "conflictNote": conflict_note,
            }
            src_keys.append(cid)

            citations_to_create.append(
                SourceCitation(
                    report_id="__PENDING__",
                    document_id=doc.id,
                    chunk_id=ch.id,
                    claim_id=claim_id,
                    claim_title=claim_title,
                    snippet=ch.content,
                    location_label=location,
                    conflict_note=conflict_note,
                )
            )
        return src_keys

    summary_claims_out: list[dict] = []
    for vc in verified_claims:
        s_ids = _register_source(vc["id"], vc["claim_title"], vc.get("chunk_ids", []))
        summary_claims_out.append(
            {
                "id": vc["id"],
                "text": vc["text"],
                "claimTitle": vc["claim_title"],
                "sourceKind": vc.get("source_kind", "verified_evidence"),
                "supportsCount": len(s_ids),
                "sourceIds": s_ids,
            }
        )

    # Heatmap & Topic frequency analysis
    heatmap_out: list[dict] = []
    topic_freq_out: list[dict] = []
    for idx, t in enumerate(topics, start=1):
        matching_cids = [
            ch.id
            for ch, _ in chunks
            if t["topic"].lower().split()[0] in ch.content.lower()
        ][:3]
        hm_id = f"hm-{idx}"
        s_ids = _register_source(
            hm_id,
            f"{t['topic']} appeared in {t['papers_count']} of {t['total_papers']} paper(s).",
            matching_cids,
        )
        heatmap_out.append(
            {
                "id": hm_id,
                "topic": t["topic"],
                "score": t["score"],
                "category": t["category"],
                "papersCount": t["papers_count"],
                "totalPapers": t["total_papers"],
                "sourceIds": s_ids,
            }
        )
        topic_freq_out.append(
            {
                "topic": t["topic"],
                "papersCount": t["papers_count"],
                "totalPapers": t["total_papers"],
                "years": t["years"],
                "totalMarks": t["total_marks"],
                "questionTypes": t["question_types"],
                "syllabusCovered": t["syllabus_covered"],
                "category": t["category"],
            }
        )

    predicted_out: list[dict] = []
    for p in predictions:
        s_ids = _register_source(p["id"], p["question"], p.get("chunk_ids", []))
        predicted_out.append(
            {
                "id": p["id"],
                "question": p["question"],
                "topic": p["topic"],
                "subtopic": p.get("subtopic", ""),
                "suggestedMarks": p.get("suggested_marks"),
                "confidenceScore": p["confidence_score"],
                "confidence": p["confidence"],
                "isEstimate": p.get("is_estimate", True),
                "disclaimer": p.get("disclaimer", ""),
                "reason": p.get("reason", ""),
                "citationLabel": p["citation_label"],
                "sourceIds": s_ids,
            }
        )

    conflicts_out: list[dict] = []
    for cf in conflicts:
        s_ids = _register_source(
            cf["id"], cf["text"], cf.get("chunk_ids", []), conflict_note="Flagged conflict"
        )
        conflicts_out.append(
            {
                "id": cf["id"],
                "text": cf["text"],
                "sourceIds": s_ids,
            }
        )

    source_counts = {
        "papers": sum(1 for d in docs if d.kind == "paper"),
        "syllabus": sum(1 for d in docs if d.kind == "syllabus"),
        "web": sum(1 for d in docs if d.kind == "web"),
        "kb": 0,
        "notes": sum(1 for d in docs if d.kind in {"note", "image", "audio", "video"}),
        "conflicts": len(conflicts_out),
    }

    stats = {
        "papersAnalysed": pattern.get("papers_analysed", 0),
        "questionsRead": pattern.get("questions_read", 0),
        "topicsScored": len(topics),
        "conflictsFlagged": len(conflicts_out),
    }

    # Replace existing report if re-running same run_id cleanly
    existing = db.query(ResearchReport).filter(ResearchReport.run_id == run_id).first()
    if existing:
        db.delete(existing)
        db.flush()

    report = ResearchReport(
        session_id=session_id,
        run_id=run_id,
        subject=subject,
        stats_json=stats,
        summary_json=summary_claims_out,
        heatmap_json=heatmap_out,
        predicted_questions_json=predicted_out,
        conflicts_json=conflicts_out,
        open_questions_json=open_questions,
        sources_catalog_json={
            "sourcesCatalog": sources_catalog,
            "sourceCounts": source_counts,
            "topicFrequency": topic_freq_out,
        },
        follow_ups_json=[],
    )
    db.add(report)
    db.flush()

    for cit in citations_to_create:
        cit.report_id = report.id
        db.add(cit)

    run = db.get(ResearchRun, run_id)
    if run:
        run.status = "completed"
        run.current_step = run.total_steps or 8
        db.commit()

    emit_run_event(
        db,
        run_id=run_id,
        event_type="report_generated",
        agent_name="Reporter",
        status="OK",
        description=f"Exam intelligence report ready ({len(predicted_out)} predictions, {len(citations_to_create)} verified citations).",
        metadata={"report_id": report.id, "citations_count": len(citations_to_create)},
        current_step=run.total_steps if run else 8,
    )

    append_audit_log(
        db,
        session_id=session_id,
        run_id=run_id,
        event_type="report_generated",
        detail=f"Generated report {report.id} with {len(citations_to_create)} verified citations.",
        actor="Reporter",
    )

    return {
        "report_id": report.id,
    }
