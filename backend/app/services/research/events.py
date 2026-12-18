"""Database-backed ordered event emitter, audit log helper, and cancellation checks."""

from datetime import datetime, timezone
from typing import Any
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...models import AuditLog, ResearchQuestion, ResearchRun, RunEvent


def emit_run_event(
    db: Session,
    *,
    run_id: str,
    event_type: str,
    agent_name: str,
    status: str,
    description: str,
    metadata: dict[str, Any] | None = None,
    current_step: int | None = None,
    total_steps: int | None = None,
) -> RunEvent:
    """Persist an ordered SSE event and mirror summary into ResearchRun."""
    run_query = db.query(ResearchRun).filter(ResearchRun.id == run_id)
    bind = db.get_bind()
    if bind is not None and bind.dialect.name != "sqlite":
        # Serialize per-run event sequence allocation across concurrent PostgreSQL workers.
        run_query = run_query.with_for_update()
    run = run_query.first()

    max_seq = (
        db.query(func.max(RunEvent.seq))
        .filter(RunEvent.run_id == run_id)
        .scalar()
    )
    next_seq = (max_seq or 0) + 1

    evt = RunEvent(
        run_id=run_id,
        seq=next_seq,
        event_type=event_type,
        agent_name=agent_name,
        status=status,
        description=description,
        metadata_json=metadata or {},
    )
    db.add(evt)

    if run:
        if current_step is not None:
            run.current_step = current_step
        if total_steps is not None:
            run.total_steps = total_steps
        summary_list = list(run.events_json or [])
        summary_list.append(
            {
                "id": evt.id,
                "seq": next_seq,
                "event_type": event_type,
                "agent": agent_name,
                "status": status,
                "description": description,
            }
        )
        run.events_json = summary_list

    db.commit()
    return evt


def append_audit_log(
    db: Session,
    *,
    session_id: str,
    run_id: str | None,
    event_type: str,
    detail: str,
    actor: str = "system",
) -> AuditLog:
    log = AuditLog(
        session_id=session_id,
        run_id=run_id,
        event_type=event_type,
        detail=detail,
        actor=actor,
    )
    db.add(log)
    db.commit()
    return log


def is_run_cancelled(db: Session, run_id: str) -> bool:
    status = db.execute(
        select(ResearchRun.status).where(ResearchRun.id == run_id)
    ).scalar_one_or_none()
    if status is None:
        return True
    return status in {"stopped", "rejected", "cancelled"}


def sync_plan_to_db(
    db: Session,
    *,
    session_id: str,
    run_id: str,
    plan_steps: list[dict[str, Any]],
) -> None:
    """Replace ResearchQuestion rows for a run with the current ordered plan."""
    db.query(ResearchQuestion).filter(ResearchQuestion.run_id == run_id).delete()
    for idx, step in enumerate(plan_steps):
        db.add(
            ResearchQuestion(
                id=step["id"],
                session_id=session_id,
                run_id=run_id,
                title=step["title"],
                status=step.get("status", "Pending"),
                sort_order=idx,
            )
        )
    db.commit()


def update_step_statuses(
    db: Session,
    *,
    run_id: str,
    plan_steps: list[dict[str, Any]],
    step_index: int | None = None,
    new_status: str | None = None,
) -> list[dict[str, Any]]:
    updated = [dict(s) for s in plan_steps]
    if step_index is not None and 0 <= step_index < len(updated) and new_status:
        updated[step_index]["status"] = new_status
        q = db.get(ResearchQuestion, updated[step_index]["id"])
        if q:
            q.status = new_status
            db.commit()
    return updated


def format_hhmm(dt: datetime | None) -> str:
    if not dt:
        return datetime.now(timezone.utc).strftime("%H:%M")
    return dt.strftime("%H:%M")
