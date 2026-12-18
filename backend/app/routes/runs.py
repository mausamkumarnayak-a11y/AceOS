"""LangGraph research run, plan, HITL approval, SSE stream, report, and follow-up routes."""

import asyncio
import json
import re
import threading
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session, sessionmaker

from ..config import Settings, get_settings
from ..db import get_db
from ..models import (
    AuditLog,
    Document,
    ResearchQuestion,
    ResearchReport,
    ResearchRun,
    RunEvent,
    SourceCitation,
)
from ..schemas import (
    ApprovalDecisionRequest,
    AskUserAnswerRequest,
    AuditLogResponse,
    CitationDetailResponse,
    CitationFlagRequest,
    CitationFlagResponse,
    FollowUpRequest,
    FollowUpResponse,
    PlanStepSchema,
    PlanUpdateRequest,
    ResearchReportResponse,
    ResearchRunCreateRequest,
    ResearchRunResponse,
    RunEventResponse,
)
from ..services.research.events import (
    append_audit_log,
    emit_run_event,
    format_hhmm,
    sync_plan_to_db,
)
from ..services.research.followup import answer_followup_question
from ..services.research.graph import resume_research_run, start_research_run
from .deps import get_owned_run, get_owned_session, require_device_id

router = APIRouter(prefix="/api", tags=["research"])

TERMINAL_RUN_STATUSES = {"completed", "failed", "stopped", "rejected"}


def _serialize_run(db: Session, run: ResearchRun) -> ResearchRunResponse:
    questions = (
        db.query(ResearchQuestion)
        .filter(ResearchQuestion.run_id == run.id)
        .order_by(ResearchQuestion.sort_order.asc())
        .all()
    )
    events = (
        db.query(RunEvent)
        .filter(RunEvent.run_id == run.id)
        .order_by(RunEvent.seq.asc())
        .all()
    )
    logs = (
        db.query(AuditLog)
        .filter(AuditLog.run_id == run.id)
        .order_by(AuditLog.created_at.asc())
        .all()
    )
    report = (
        db.query(ResearchReport)
        .filter(ResearchReport.run_id == run.id)
        .first()
    )

    return ResearchRunResponse(
        id=run.id,
        session_id=run.session_id,
        goal=run.goal,
        status=run.status,
        currentStep=run.current_step,
        totalSteps=run.total_steps,
        isReplay=run.is_replay,
        plan=[
            PlanStepSchema(id=q.id, title=q.title, status=q.status)
            for q in questions
        ],
        events=[
            RunEventResponse(
                id=e.id,
                run_id=e.run_id,
                seq=e.seq,
                event_type=e.event_type,
                agent_name=e.agent_name,
                status=e.status,
                description=e.description,
                metadata=e.metadata_json or {},
                timestamp=e.created_at,
            )
            for e in events
        ],
        approvalRequest=run.approval_request_json,
        askUser=run.ask_user_json,
        auditLog=[
            AuditLogResponse(
                id=l.id,
                time=format_hhmm(l.created_at),
                event_type=l.event_type,
                text=l.detail,
                actor=l.actor,
                created_at=l.created_at,
            )
            for l in logs
        ],
        report_id=report.id if report else None,
        error_message=run.error_message,
        created_at=run.created_at,
        updated_at=run.updated_at,
    )


def _serialize_citations(db: Session, report_id: str) -> list[CitationDetailResponse]:
    rows = (
        db.query(SourceCitation, Document, ResearchReport)
        .join(ResearchReport, SourceCitation.report_id == ResearchReport.id)
        .outerjoin(Document, SourceCitation.document_id == Document.id)
        .filter(SourceCitation.report_id == report_id)
        .all()
    )
    out: list[CitationDetailResponse] = []
    for cit, doc, _rep in rows:
        page_num = None
        q_num = None
        if cit.chunk:
            page_num = cit.chunk.page_number
            q_num = cit.chunk.question_number
        out.append(
            CitationDetailResponse(
                id=cit.id,
                claim_id=cit.claim_id,
                claim_title=cit.claim_title,
                document_id=cit.document_id,
                chunk_id=cit.chunk_id,
                source_title=doc.title if doc else "Unknown source",
                source_kind=doc.kind if doc else "source",
                page_number=page_num,
                question_number=q_num,
                snippet=cit.snippet,
                conflict_note=cit.conflict_note,
                flagged=cit.flagged,
            )
        )
    return out


@router.post("/sessions/{session_id}/runs", response_model=ResearchRunResponse, status_code=201)
def create_research_run(
    session_id: str,
    payload: ResearchRunCreateRequest | None = None,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ResearchRunResponse:
    """Start a new LangGraph research run and pause at plan approval."""
    session = get_owned_session(db, session_id, device_id)
    body = payload or ResearchRunCreateRequest()
    goal = (body.goal or "").strip() or f"What will be asked in {session.subject}?"

    # Idempotency check to avoid duplicate runs on retried requests
    if body.idempotency_key:
        existing_idem = (
            db.query(ResearchRun)
            .filter(
                ResearchRun.session_id == session.id,
                ResearchRun.idempotency_key == body.idempotency_key,
            )
            .first()
        )
        if existing_idem:
            return _serialize_run(db, existing_idem)

    active_run = (
        db.query(ResearchRun)
        .filter(
            ResearchRun.session_id == session.id,
            ResearchRun.status.in_(["pending", "running", "awaiting_approval"]),
            ResearchRun.goal == goal,
        )
        .order_by(ResearchRun.created_at.desc())
        .first()
    )
    if active_run:
        return _serialize_run(db, active_run)

    run = ResearchRun(
        session_id=session.id,
        goal=goal,
        status="pending",
        current_step=0,
        total_steps=8,
        is_replay=False,
        idempotency_key=body.idempotency_key,
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    updated_run = start_research_run(
        db=db,
        session=session,
        run=run,
        settings=settings,
    )
    return _serialize_run(db, updated_run)


@router.get("/runs/{run_id}", response_model=ResearchRunResponse)
def get_research_run(
    run_id: str,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
) -> ResearchRunResponse:
    """Retrieve current research run state, plan, events, and audit logs."""
    run = get_owned_run(db, run_id, device_id)
    return _serialize_run(db, run)


@router.put("/runs/{run_id}/plan", response_model=ResearchRunResponse)
def update_research_plan(
    run_id: str,
    payload: PlanUpdateRequest,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
) -> ResearchRunResponse:
    """Allow the user to edit, reorder, rename, or add/remove plan steps."""
    run = get_owned_run(db, run_id, device_id)
    if run.status in {"completed", "stopped", "rejected"}:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot edit plan while run is in '{run.status}' state.",
        )

    plan_dicts = [step.model_dump() for step in payload.plan]
    sync_plan_to_db(db, session_id=run.session_id, run_id=run.id, plan_steps=plan_dicts)
    run.total_steps = len(plan_dicts) + 2
    db.commit()

    append_audit_log(
        db,
        session_id=run.session_id,
        run_id=run.id,
        event_type="plan_edited",
        detail=f"Plan updated to {len(plan_dicts)} step(s).",
        actor=f"device:{device_id[:8]}",
    )
    emit_run_event(
        db,
        run_id=run.id,
        event_type="plan_edited",
        agent_name="User",
        status="OK",
        description=f"Research plan updated ({len(plan_dicts)} steps).",
        metadata={"plan": plan_dicts},
    )

    db.refresh(run)
    return _serialize_run(db, run)


@router.post("/runs/{run_id}/approve", response_model=ResearchRunResponse)
def approve_or_reject_run(
    run_id: str,
    payload: ApprovalDecisionRequest,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ResearchRunResponse:
    """Approve or reject the paused research plan and resume the LangGraph workflow."""
    run = get_owned_run(db, run_id, device_id)
    if run.status != "awaiting_approval":
        raise HTTPException(
            status_code=409,
            detail=f"Run is '{run.status}', not awaiting approval.",
        )

    edited_plan = [s.model_dump() for s in payload.edited_plan] if payload.edited_plan else None
    actor_label = f"device:{device_id[:8]}"

    if payload.decision == "approve":
        run.status = "running"
        if run.approval_request_json:
            req = dict(run.approval_request_json)
            req["status"] = "approved"
            run.approval_request_json = req
        db.commit()

        append_audit_log(
            db,
            session_id=run.session_id,
            run_id=run.id,
            event_type="plan_approved",
            detail="User approved research plan execution.",
            actor=actor_label,
        )
        emit_run_event(
            db,
            run_id=run.id,
            event_type="plan_approved",
            agent_name="Coordinator",
            status="OK",
            description="Plan approved by user; resuming multi-agent research.",
        )

    SessionMaker = sessionmaker(bind=db.get_bind(), autoflush=False, autocommit=False)

    if payload.wait or payload.decision == "reject":
        resume_research_run(
            session_factory=SessionMaker,
            run_id=run.id,
            decision=payload.decision,
            settings=settings,
            edited_plan=edited_plan,
            reason=payload.reason,
        )
    else:
        worker = threading.Thread(
            target=resume_research_run,
            kwargs={
                "session_factory": SessionMaker,
                "run_id": run.id,
                "decision": "approve",
                "settings": settings,
                "edited_plan": edited_plan,
                "reason": payload.reason,
            },
            daemon=True,
        )
        worker.start()

    db.expire_all()
    refreshed = db.get(ResearchRun, run.id) or run
    return _serialize_run(db, refreshed)


@router.post("/runs/{run_id}/answer", response_model=ResearchRunResponse)
def answer_run_question(
    run_id: str,
    payload: AskUserAnswerRequest,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
) -> ResearchRunResponse:
    """Record a user answer to an unresolved metadata question (e.g. missing paper year)."""
    run = get_owned_run(db, run_id, device_id)
    ans = payload.answer.strip()

    ask_state = dict(run.ask_user_json or {"id": "ask-1", "question": "User clarification"})
    ask_state["answeredValue"] = ans
    run.ask_user_json = ask_state

    target_doc_id = payload.document_id or ask_state.get("document_id")
    if target_doc_id:
        doc = db.get(Document, target_doc_id)
        year_match = re.search(r"\b(20[0-3][0-9])\b", ans)
        if doc and doc.session_id == run.session_id and year_match:
            doc.paper_year = int(year_match.group(1))

    db.commit()

    append_audit_log(
        db,
        session_id=run.session_id,
        run_id=run.id,
        event_type="user_answered",
        detail=f"User answered clarification: {ans}",
        actor=f"device:{device_id[:8]}",
    )
    emit_run_event(
        db,
        run_id=run.id,
        event_type="user_answered",
        agent_name="User",
        status="OK",
        description=f"User provided clarification: {ans}",
        metadata={"answer": ans, "document_id": target_doc_id},
    )

    db.refresh(run)
    return _serialize_run(db, run)


@router.post("/runs/{run_id}/stop", response_model=ResearchRunResponse)
def stop_research_run(
    run_id: str,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
) -> ResearchRunResponse:
    """Cancel an active or paused research run cleanly."""
    run = get_owned_run(db, run_id, device_id)
    if run.status in {"completed", "stopped", "rejected"}:
        return _serialize_run(db, run)

    run.status = "stopped"
    running_steps = (
        db.query(ResearchQuestion)
        .filter(ResearchQuestion.run_id == run.id, ResearchQuestion.status == "Running")
        .all()
    )
    for step in running_steps:
        step.status = "Failed"
    db.commit()

    emit_run_event(
        db,
        run_id=run.id,
        event_type="research_stopped",
        agent_name="Coordinator",
        status="Stopped",
        description="Research run stopped by user.",
    )
    append_audit_log(
        db,
        session_id=run.session_id,
        run_id=run.id,
        event_type="run_stopped",
        detail="Run stopped by user.",
        actor=f"device:{device_id[:8]}",
    )

    db.refresh(run)
    return _serialize_run(db, run)


@router.get("/runs/{run_id}/events")
async def stream_run_events(
    run_id: str,
    request: Request,
    after_seq: int = Query(default=0, ge=0),
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Stream persisted workflow events over Server-Sent Events (SSE) with reconnect support."""
    run = get_owned_run(db, run_id, device_id)
    SessionMaker = sessionmaker(bind=db.get_bind(), autoflush=False, autocommit=False)

    start_seq = after_seq
    if last_event_id and last_event_id.isdigit():
        start_seq = max(start_seq, int(last_event_id))

    async def event_generator():
        cursor = start_seq
        idle_elapsed = 0.0

        while True:
            if await request.is_disconnected():
                break

            with SessionMaker() as poll_db:
                new_events = (
                    poll_db.query(RunEvent)
                    .filter(RunEvent.run_id == run.id, RunEvent.seq > cursor)
                    .order_by(RunEvent.seq.asc())
                    .all()
                )
                current_run = poll_db.get(ResearchRun, run.id)
                current_status = current_run.status if current_run else "stopped"

            if new_events:
                idle_elapsed = 0.0
                for evt in new_events:
                    cursor = evt.seq
                    payload = {
                        "id": evt.id,
                        "run_id": evt.run_id,
                        "seq": evt.seq,
                        "event_type": evt.event_type,
                        "agent_name": evt.agent_name,
                        "status": evt.status,
                        "description": evt.description,
                        "metadata": evt.metadata_json or {},
                        "timestamp": evt.created_at.isoformat(),
                    }
                    yield (
                        f"id: {evt.seq}\n"
                        f"event: {evt.event_type}\n"
                        f"data: {json.dumps(payload)}\n\n"
                    )

            if current_status in TERMINAL_RUN_STATUSES:
                # Flush any final events emitted right as status became terminal
                with SessionMaker() as flush_db:
                    tail_events = (
                        flush_db.query(RunEvent)
                        .filter(RunEvent.run_id == run.id, RunEvent.seq > cursor)
                        .order_by(RunEvent.seq.asc())
                        .all()
                    )
                for evt in tail_events:
                    cursor = evt.seq
                    payload = {
                        "id": evt.id,
                        "run_id": evt.run_id,
                        "seq": evt.seq,
                        "event_type": evt.event_type,
                        "agent_name": evt.agent_name,
                        "status": evt.status,
                        "description": evt.description,
                        "metadata": evt.metadata_json or {},
                        "timestamp": evt.created_at.isoformat(),
                    }
                    yield (
                        f"id: {evt.seq}\n"
                        f"event: {evt.event_type}\n"
                        f"data: {json.dumps(payload)}\n\n"
                    )
                break

            await asyncio.sleep(settings.sse_poll_interval_seconds)
            idle_elapsed += settings.sse_poll_interval_seconds
            if idle_elapsed >= settings.sse_heartbeat_seconds:
                idle_elapsed = 0.0
                yield ": heartbeat\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/runs/{run_id}/report", response_model=ResearchReportResponse)
def get_run_report(
    run_id: str,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
) -> ResearchReportResponse:
    """Retrieve the verified exam intelligence report for a completed research run."""
    run = get_owned_run(db, run_id, device_id)
    report = (
        db.query(ResearchReport)
        .filter(ResearchReport.run_id == run.id)
        .first()
    )
    if not report:
        raise HTTPException(
            status_code=404,
            detail="Report is not ready yet for this research run.",
        )

    catalog_bundle = report.sources_catalog_json or {}
    citations = _serialize_citations(db, report.id)
    flagged_claim_ids = sorted({c.claim_id for c in citations if c.flagged})

    return ResearchReportResponse(
        id=report.id,
        run_id=report.run_id,
        session_id=report.session_id,
        subject=report.subject,
        stats=report.stats_json or {},
        summaryClaims=report.summary_json or [],
        topicFrequency=catalog_bundle.get("topicFrequency", []),
        heatmap=report.heatmap_json or [],
        predictedQuestions=report.predicted_questions_json or [],
        conflicts=report.conflicts_json or [],
        openQuestions=report.open_questions_json or [],
        sourceCounts=catalog_bundle.get("sourceCounts", {}),
        sourcesCatalog=catalog_bundle.get("sourcesCatalog", {}),
        followUps=report.follow_ups_json or [],
        citations=citations,
        flaggedClaimIds=flagged_claim_ids,
        created_at=report.created_at,
    )


@router.post("/runs/{run_id}/citations/flag", response_model=CitationFlagResponse)
def flag_report_claim(
    run_id: str,
    payload: CitationFlagRequest,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
) -> CitationFlagResponse:
    """Persist a user flag on a report claim/citation and record it in AuditLog."""
    run = get_owned_run(db, run_id, device_id)
    report = (
        db.query(ResearchReport)
        .filter(ResearchReport.run_id == run.id)
        .first()
    )
    if not report:
        raise HTTPException(
            status_code=404,
            detail="Report not found for this research run.",
        )

    citations = (
        db.query(SourceCitation)
        .filter(SourceCitation.report_id == report.id)
        .all()
    )
    updated_count = 0
    for cit in citations:
        if cit.claim_id == payload.claim_id or (
            payload.source_ids and cit.chunk_id in payload.source_ids
        ):
            cit.flagged = payload.flagged
            updated_count += 1

    if updated_count == 0:
        # Persist a claim-level flag record when a UI-synthesized claim ID has no direct DB citation row
        db.add(
            SourceCitation(
                report_id=report.id,
                chunk_id=payload.source_ids[0] if payload.source_ids else None,
                claim_id=payload.claim_id,
                claim_title=payload.source_title or payload.claim_id,
                snippet="Flagged by student during report review.",
                flagged=payload.flagged,
            )
        )
        updated_count = 1

    db.commit()
    append_audit_log(
        db,
        session_id=run.session_id,
        run_id=run.id,
        event_type="citation_flagged" if payload.flagged else "citation_unflagged",
        detail=f"Flagged source claim ({payload.source_title or payload.claim_id})",
        actor="user",
    )

    refreshed_flagged = sorted(
        {
            row[0]
            for row in db.query(SourceCitation.claim_id)
            .filter(SourceCitation.report_id == report.id, SourceCitation.flagged.is_(True))
            .all()
        }
    )
    return CitationFlagResponse(
        run_id=run.id,
        claim_id=payload.claim_id,
        flagged=payload.flagged,
        updated_count=updated_count,
        flaggedClaimIds=refreshed_flagged,
    )


@router.post("/sessions/{session_id}/followup", response_model=FollowUpResponse)
def ask_session_followup(
    session_id: str,
    payload: FollowUpRequest,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> FollowUpResponse:
    """Answer a follow-up question grounded in stored session documents and report."""
    session = get_owned_session(db, session_id, device_id)
    if payload.run_id:
        run = get_owned_run(db, payload.run_id, device_id)
        if run.session_id != session.id:
            raise HTTPException(status_code=404, detail="Run does not belong to this session.")

    result = answer_followup_question(
        db=db,
        session_id=session.id,
        question=payload.question.strip(),
        settings=settings,
        run_id=payload.run_id,
    )
    return FollowUpResponse(**result)
