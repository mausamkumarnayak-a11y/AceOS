"""Verification Agent: verifies citations against stored chunks and detects source conflicts."""

import uuid
from sqlalchemy.orm import Session

from ...config import Settings
from ...models import Document, DocumentChunk
from ..retrieval import verify_citations_batch
from .events import emit_run_event, is_run_cancelled, update_step_statuses
from .state import ResearchState, VerificationConflict, VerifiedClaim


def run_verifier_agent(
    state: ResearchState,
    db: Session,
    _settings: Settings,
) -> dict:
    run_id = state["run_id"]
    session_id = state["session_id"]
    if is_run_cancelled(db, run_id):
        return {"cancelled": True}

    plan = list(state.get("plan") or [])
    if len(plan) > 5:
        plan = update_step_statuses(db, run_id=run_id, plan_steps=plan, step_index=5, new_status="Running")

    emit_run_event(
        db,
        run_id=run_id,
        event_type="agent_started",
        agent_name="Verifier",
        status="Running",
        description="Verifying citations against stored chunks and checking for source conflicts.",
        current_step=7,
    )

    verified_claims: list[VerifiedClaim] = []
    open_questions: list[dict] = []
    conflicts: list[VerificationConflict] = []

    # Batch-verify all cited chunk IDs in a single DB query
    concepts = (state.get("document_findings") or {}).get("concepts", [])
    raw_preds = state.get("predictions") or []
    all_cids: list[str] = []
    for c in concepts:
        all_cids.extend(c.get("chunk_ids", []))
    for pred in raw_preds:
        all_cids.extend(pred.get("chunk_ids", []))
    verified_map = verify_citations_batch(db, session_id, all_cids)

    # 1. Verify concept findings from DocumentResearcher
    for idx, c in enumerate(concepts, start=1):
        valid_cids = [cid for cid in c.get("chunk_ids", []) if cid in verified_map]

        if valid_cids:
            verified_claims.append(
                VerifiedClaim(
                    id=f"claim-{idx}",
                    text=c["summary"],
                    claim_title=f"{c['topic']}: {c['summary'][:120]}",
                    source_kind="ai_synthesis"
                    if (state.get("document_findings") or {}).get("ai_used")
                    else "verified_evidence",
                    chunk_ids=valid_cids,
                )
            )
        else:
            open_questions.append(
                {
                    "id": f"oq-unsup-{idx}",
                    "text": f"Unverified finding moved to open questions: {c.get('topic', 'Unknown')} (no matching stored chunk).",
                }
            )

    # 2. Verify predicted questions have real DB chunks
    verified_predictions: list[dict] = []
    for pred in raw_preds:
        valid_cids = [cid for cid in pred.get("chunk_ids", []) if cid in verified_map]
        if valid_cids:
            pred_copy = dict(pred)
            pred_copy["chunk_ids"] = valid_cids
            verified_predictions.append(pred_copy)
        else:
            open_questions.append(
                {
                    "id": f"oq-pred-{uuid.uuid4().hex[:6]}",
                    "text": f"Could not verify citation for predicted topic '{pred.get('topic', '')}'.",
                }
            )

    # 3. Conflict detection: syllabus vs past paper gaps & cross-source inconsistencies
    syl_analysis = state.get("syllabus_analysis") or {}
    rep_rows = (
        db.query(DocumentChunk, Document.kind)
        .join(Document, DocumentChunk.document_id == Document.id)
        .filter(Document.session_id == session_id, Document.kind.in_(["syllabus", "paper"]))
        .all()
    )
    syl_chunk = next((ch for ch, k in rep_rows if k == "syllabus"), None)
    paper_chunk = next((ch for ch, k in rep_rows if k == "paper"), None)

    for gap_topic in syl_analysis.get("insufficient_coverage_topics", [])[:3]:
        if paper_chunk is not None:
            cids = [c.id for c in (syl_chunk, paper_chunk) if c is not None]
            conflicts.append(
                VerificationConflict(
                    id=f"conf-{uuid.uuid4().hex[:6]}",
                    text=f"Syllabus topic '{gap_topic}' has no matching coverage in uploaded past papers.",
                    chunk_ids=cids,
                )
            )

    for unlisted in syl_analysis.get("unlisted_paper_topics", [])[:3]:
        cids = [c.id for c in (paper_chunk, syl_chunk) if c is not None]
        conflicts.append(
            VerificationConflict(
                id=f"conf-{uuid.uuid4().hex[:6]}",
                text=f"Past paper topic ({unlisted}) was not matched in the uploaded syllabus.",
                chunk_ids=cids,
            )
        )

    # 4. Flag insufficient historical data or unanswered questions
    pattern = state.get("pattern_analysis") or {}
    if pattern.get("insufficient_historical_data"):
        open_questions.append(
            {
                "id": f"oq-hist-{uuid.uuid4().hex[:6]}",
                "text": pattern.get(
                    "trend_note",
                    "Insufficient historical papers to establish multi-year exam trends.",
                ),
            }
        )

    ask_user = state.get("ask_user")
    if ask_user and not ask_user.get("answeredValue"):
        open_questions.append(
            {
                "id": f"oq-ask-{uuid.uuid4().hex[:6]}",
                "text": ask_user.get("question", "Missing paper metadata."),
            }
        )

    if not verified_claims and not open_questions:
        open_questions.append(
            {
                "id": f"oq-empty-{uuid.uuid4().hex[:6]}",
                "text": "Insufficient source evidence uploaded to verify key claims.",
            }
        )

    for conf in conflicts:
        emit_run_event(
            db,
            run_id=run_id,
            event_type="conflict_detected",
            agent_name="Verifier",
            status="Warning",
            description=conf.text,
            metadata={"conflict_id": conf.id, "chunk_ids": conf.chunk_ids},
            current_step=7,
        )

    emit_run_event(
        db,
        run_id=run_id,
        event_type="verification_completed",
        agent_name="Verifier",
        status="OK",
        description=(
            f"Verified {len(verified_claims)} claim(s) and {len(verified_predictions)} prediction(s); "
            f"flagged {len(conflicts)} conflict(s) and {len(open_questions)} open question(s)."
        ),
        metadata={
            "verified_claims": len(verified_claims),
            "conflicts": len(conflicts),
            "open_questions": len(open_questions),
        },
        current_step=7,
    )

    if len(plan) > 5:
        plan = update_step_statuses(db, run_id=run_id, plan_steps=plan, step_index=5, new_status="Done")
    return {
        "plan": plan,
        "predictions": verified_predictions,
        "verified_claims": [vc.model_dump() for vc in verified_claims],
        "conflicts": [cf.model_dump() for cf in conflicts],
        "open_questions": open_questions,
    }
