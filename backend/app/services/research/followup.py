"""Grounded follow-up question answering over stored session documents and report."""

from datetime import datetime, timezone
import uuid
from sqlalchemy.orm import Session

from ...config import Settings
from ...models import ResearchReport
from ..ai_client import AIClientError, ask_ai_json
from ..retrieval import KeywordRetriever, RetrievalFilters, verify_citation_against_db
from .events import append_audit_log


def answer_followup_question(
    *,
    db: Session,
    session_id: str,
    question: str,
    settings: Settings,
    run_id: str | None = None,
) -> dict:
    """Answer a follow-up question strictly from stored document chunks with verified citations."""
    report_query = db.query(ResearchReport).filter(ResearchReport.session_id == session_id)
    if run_id:
        report_query = report_query.filter(ResearchReport.run_id == run_id)
    report = report_query.order_by(ResearchReport.created_at.desc()).first()

    retriever = KeywordRetriever()
    hits = retriever.retrieve(
        db,
        question,
        RetrievalFilters(session_id=session_id),
        top_k=5,
        allow_broad=False,
    )

    if not hits:
        entry = {
            "id": f"fu-{uuid.uuid4().hex[:8]}",
            "question": question,
            "answer": (
                "The uploaded documents do not contain enough evidence to answer this "
                "question reliably. Please upload relevant notes or past papers."
            ),
            "sufficient_evidence": False,
            "traceNote": "keyword_retrieve(0 hits) -> insufficient_evidence",
            "sourceIds": [],
            "citations": [],
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        if report:
            follow_ups = list(report.follow_ups_json or [])
            follow_ups.insert(0, entry)
            report.follow_ups_json = follow_ups
            db.commit()
        append_audit_log(
            db,
            session_id=session_id,
            run_id=report.run_id if report else run_id,
            event_type="followup_answered",
            detail=f"Follow-up had insufficient evidence: {question[:100]}",
            actor="Researcher",
        )
        return entry

    ai_used = False
    answer_text = ""
    cited_chunk_ids: list[str] = []

    if settings.nvidia_api_key:
        context = "\n".join(
            f"[{ev.chunk_id}] ({ev.source_title}, p.{ev.page_number}): {ev.snippet[:350]}"
            for ev in hits
        )
        sys_prompt = (
            "You are AceOS Follow-Up QA. Answer ONLY using <evidence>. "
            "If <evidence> does not answer the question, state that clearly and set sufficient_evidence=false. "
            "Return JSON: {answer, sufficient_evidence, chunk_ids}."
        )
        user_prompt = f"Question: {question}\n<evidence>\n{context}\n</evidence>"
        try:
            res = ask_ai_json(sys_prompt, user_prompt, settings=settings)
            candidate_ans = str(res.get("answer", "")).strip()
            if candidate_ans:
                answer_text = candidate_ans
                ai_used = True
                raw_cids = res.get("chunk_ids", [])
                if isinstance(raw_cids, list):
                    cited_chunk_ids = [str(c) for c in raw_cids]
        except AIClientError:
            pass

    # Verify all citations against stored DB chunks
    verified_citations: list[dict] = []
    valid_source_ids: list[str] = []
    candidate_ids = cited_chunk_ids or [ev.chunk_id for ev in hits[:3]]
    for cid in candidate_ids:
        ev = verify_citation_against_db(db, session_id, cid)
        if ev:
            valid_source_ids.append(ev.chunk_id)
            verified_citations.append(
                {
                    "id": f"fucit-{ev.chunk_id[:8]}",
                    "claim_id": f"fu-{question[:16]}",
                    "claim_title": question,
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

    if not answer_text:
        top_snippets = "; ".join(
            f"{ev.source_title} (p.{ev.page_number or 1}): {ev.snippet.splitlines()[0][:160]}"
            for ev in hits[:2]
        )
        answer_text = f"Based on your uploaded sources: {top_snippets}"

    entry = {
        "id": f"fu-{uuid.uuid4().hex[:8]}",
        "question": question,
        "answer": answer_text,
        "sufficient_evidence": bool(verified_citations),
        "traceNote": (
            f"retrieve({len(hits)} hits) -> {'ai_qa' if ai_used else 'grounded_summary'} -> verify_citations"
        ),
        "sourceIds": valid_source_ids,
        "citations": verified_citations,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    if report:
        # Ensure sourcesCatalog on report includes any cited chunk for SourcesDrawer lookup
        catalog_bundle = dict(report.sources_catalog_json or {})
        sources_catalog = dict(catalog_bundle.get("sourcesCatalog") or {})
        for cit in verified_citations:
            cid = cit["chunk_id"]
            if cid and cid not in sources_catalog:
                sources_catalog[cid] = {
                    "id": cid,
                    "kind": cit["source_kind"],
                    "kindLabel": cit["source_kind"].title(),
                    "title": cit["source_title"],
                    "location": f"Page {cit['page_number'] or 1}",
                    "url": None,
                    "accessedAt": None,
                    "snippet": cit["snippet"],
                    "conflictNote": None,
                }
        catalog_bundle["sourcesCatalog"] = sources_catalog
        report.sources_catalog_json = catalog_bundle

        follow_ups = list(report.follow_ups_json or [])
        follow_ups.insert(0, entry)
        report.follow_ups_json = follow_ups
        db.commit()

    append_audit_log(
        db,
        session_id=session_id,
        run_id=report.run_id if report else run_id,
        event_type="followup_answered",
        detail=f"Answered follow-up question with {len(verified_citations)} citation(s).",
        actor="Researcher",
    )

    return entry
