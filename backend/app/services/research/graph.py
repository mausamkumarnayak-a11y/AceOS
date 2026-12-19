"""LangGraph StateGraph coordinator with SQLite/PostgreSQL checkpointing and HIL interrupts."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import logging
import sqlite3
import time
from typing import Any
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from sqlalchemy.orm import Session, sessionmaker

from ...config import Settings, to_psycopg_dsn
from ...models import ResearchRun, StudySession
from ..topic_guide import ensure_topic_guide_chunks
from .doc_researcher import run_doc_researcher_agent
from .events import append_audit_log, emit_run_event, is_run_cancelled, sync_plan_to_db
from .pattern_analyzer import run_pattern_analyzer_agent
from .planner import run_planner_agent
from .predictor import run_predictor_agent
from .reporter import run_reporter_agent
from .state import ResearchState
from .syllabus_analyzer import run_syllabus_analyzer_agent
from .verifier import run_verifier_agent


def _timed(name: str, fn):
    """Log a warning when a research step is slow, so bottlenecks show up in Render logs."""

    def wrapper(state):
        started = time.monotonic()
        try:
            return fn(state)
        finally:
            elapsed = time.monotonic() - started
            if elapsed > 5:
                logging.getLogger("aceos.research").warning(
                    "Research step '%s' took %.1fs", name, elapsed
                )

    return wrapper


def build_research_graph(db: Session, settings: Settings, checkpointer: BaseCheckpointSaver):
    """Compile the multi-agent research StateGraph with persistent checkpointing."""
    NodeSessionLocal = sessionmaker(bind=db.get_bind(), autoflush=False, autocommit=False, expire_on_commit=False)
    is_sqlite = db.get_bind().dialect.name == "sqlite"

    def planner_node(state: ResearchState) -> dict:
        return run_planner_agent(state, db, settings)

    def human_approval_node(state: ResearchState) -> dict:
        # Pause execution here until POST /api/runs/{id}/approve resumes the thread
        resume_payload = interrupt(
            {
                "run_id": state["run_id"],
                "plan": state.get("plan", []),
                "ask_user": state.get("ask_user"),
            }
        )
        decision = (resume_payload or {}).get("decision", "reject")
        edited_plan = (resume_payload or {}).get("edited_plan")
        reason = (resume_payload or {}).get("reason")

        next_plan = state.get("plan", [])
        if isinstance(edited_plan, list) and edited_plan:
            next_plan = edited_plan
            sync_plan_to_db(
                db,
                session_id=state["session_id"],
                run_id=state["run_id"],
                plan_steps=next_plan,
            )

        return {
            "plan": next_plan,
            "approval_status": "approved" if decision == "approve" else "rejected",
            "approval_reason": reason,
        }

    def route_after_approval(state: ResearchState) -> str:
        if state.get("cancelled") or is_run_cancelled(db, state["run_id"]):
            return END
        if state.get("approval_status") == "approved":
            return "parallel_research"
        return END

    def parallel_research_node(state: ResearchState) -> dict:
        """Run independent DocumentResearcher and SyllabusAnalyzer concurrently on PostgreSQL."""
        if is_sqlite:
            doc_out = run_doc_researcher_agent(state, db, settings)
            syl_out = run_syllabus_analyzer_agent(state, db, settings)
            merged = dict(doc_out)
            merged.update(syl_out)
            return merged

        def _run_doc() -> dict:
            with NodeSessionLocal() as node_db:
                return run_doc_researcher_agent(state, node_db, settings)

        def _run_syl() -> dict:
            with NodeSessionLocal() as node_db:
                return run_syllabus_analyzer_agent(state, node_db, settings)

        with ThreadPoolExecutor(max_workers=2) as pool:
            f_doc = pool.submit(_run_doc)
            f_syl = pool.submit(_run_syl)
            doc_out = f_doc.result()
            syl_out = f_syl.result()

        merged = dict(doc_out)
        if syl_out.get("cancelled") or doc_out.get("cancelled"):
            merged["cancelled"] = True
        if "syllabus_analysis" in syl_out:
            merged["syllabus_analysis"] = syl_out["syllabus_analysis"]
        return merged

    def pattern_analyzer_node(state: ResearchState) -> dict:
        return run_pattern_analyzer_agent(state, db, settings)

    def predictor_node(state: ResearchState) -> dict:
        return run_predictor_agent(state, db, settings)

    def verifier_node(state: ResearchState) -> dict:
        return run_verifier_agent(state, db, settings)

    def reporter_node(state: ResearchState) -> dict:
        return run_reporter_agent(state, db, settings)

    def route_if_active(next_node: str):
        def _router(state: ResearchState) -> str:
            if state.get("cancelled") or is_run_cancelled(db, state["run_id"]):
                return END
            return next_node
        return _router

    builder = StateGraph(ResearchState)
    builder.add_node("planner", _timed("planner", planner_node))
    builder.add_node("human_approval", human_approval_node)
    builder.add_node("parallel_research", _timed("parallel_research", parallel_research_node))
    builder.add_node("pattern_analyzer", _timed("pattern_analyzer", pattern_analyzer_node))
    builder.add_node("predictor", _timed("predictor", predictor_node))
    builder.add_node("verifier", _timed("verifier", verifier_node))
    builder.add_node("reporter", _timed("reporter", reporter_node))

    builder.add_edge(START, "planner")
    builder.add_edge("planner", "human_approval")
    builder.add_conditional_edges(
        "human_approval",
        route_after_approval,
        {"parallel_research": "parallel_research", END: END},
    )
    builder.add_conditional_edges(
        "parallel_research",
        route_if_active("pattern_analyzer"),
        {"pattern_analyzer": "pattern_analyzer", END: END},
    )
    builder.add_conditional_edges(
        "pattern_analyzer",
        route_if_active("predictor"),
        {"predictor": "predictor", END: END},
    )
    builder.add_conditional_edges(
        "predictor",
        route_if_active("verifier"),
        {"verifier": "verifier", END: END},
    )
    builder.add_conditional_edges(
        "verifier",
        route_if_active("reporter"),
        {"reporter": "reporter", END: END},
    )
    builder.add_edge("reporter", END)

    return builder.compile(checkpointer=checkpointer)


def resolve_checkpoint_target(
    settings: Settings, checkpoint_db_path: str | None = None
) -> tuple[str, str]:
    """Resolve whether LangGraph should use PostgresSaver or SqliteSaver."""
    if checkpoint_db_path:
        cleaned = checkpoint_db_path.strip()
        if cleaned.startswith(("postgres://", "postgresql://", "postgresql+psycopg://")):
            return ("postgres", to_psycopg_dsn(cleaned, settings.db_sslmode or None))
        return ("sqlite", cleaned)

    if settings.langgraph_checkpoint_url:
        return (
            "postgres",
            to_psycopg_dsn(settings.langgraph_checkpoint_url, settings.db_sslmode or None),
        )

    if settings.database_url.startswith(("postgres://", "postgresql://", "postgresql+psycopg://")):
        return (
            "postgres",
            to_psycopg_dsn(settings.database_url, settings.db_sslmode or None),
        )

    return ("sqlite", settings.langgraph_checkpoint_db)


_POSTGRES_SETUP_DONE: set[str] = set()


@contextmanager
def _open_checkpointer(
    settings: Settings, checkpoint_db_path: str | None = None
) -> Iterator[BaseCheckpointSaver]:
    backend_kind, target = resolve_checkpoint_target(settings, checkpoint_db_path)
    if backend_kind == "postgres":
        with PostgresSaver.from_conn_string(target) as saver:
            if target not in _POSTGRES_SETUP_DONE:
                saver.setup()
                _POSTGRES_SETUP_DONE.add(target)
            yield saver
        return

    conn = sqlite3.connect(target, check_same_thread=False)
    try:
        saver = SqliteSaver(conn)
        saver.setup()
        yield saver
    finally:
        conn.close()


def start_research_run(
    *,
    db: Session,
    session: StudySession,
    run: ResearchRun,
    settings: Settings,
    checkpoint_db_path: str | None = None,
) -> ResearchRun:
    """Invoke the LangGraph workflow up to the human approval interrupt."""
    try:
        ensure_topic_guide_chunks(db, session, settings)
        with _open_checkpointer(settings, checkpoint_db_path) as saver:
            graph = build_research_graph(db, settings, saver)
            initial_state: ResearchState = {
                "run_id": run.id,
                "session_id": session.id,
                "device_id": session.device_id,
                "subject": session.subject,
                "topic_prompt": session.topic_prompt,
                "goal": run.goal,
                "cancelled": False,
            }
            config = {"configurable": {"thread_id": run.id}}
            result = graph.invoke(initial_state, config=config)

            db.expire_all()
            refreshed = db.get(ResearchRun, run.id)
            if refreshed:
                refreshed.state_json = {
                    "plan": result.get("plan", []),
                    "ask_user": result.get("ask_user"),
                }
                db.commit()
                db.refresh(refreshed)
                return refreshed
            return run
    except Exception as exc:
        db.rollback()
        failed_run = db.get(ResearchRun, run.id)
        if failed_run:
            failed_run.status = "failed"
            failed_run.error_message = f"Planner failed: {type(exc).__name__}"
            db.commit()
            emit_run_event(
                db,
                run_id=run.id,
                event_type="research_failed",
                agent_name="Planner",
                status="Failed",
                description=f"Research failed during planning ({type(exc).__name__}).",
            )
        raise


def resume_research_run(
    *,
    session_factory: sessionmaker,
    run_id: str,
    decision: str,
    settings: Settings,
    edited_plan: list[dict[str, Any]] | None = None,
    reason: str | None = None,
    checkpoint_db_path: str | None = None,
) -> None:
    """Resume a paused LangGraph research run after user approval or rejection."""
    db = session_factory()
    try:
        with _open_checkpointer(settings, checkpoint_db_path) as saver:
            run = db.get(ResearchRun, run_id)
            if not run:
                return
            if is_run_cancelled(db, run_id):
                return

            if decision == "reject":
                run.status = "rejected"
                if run.approval_request_json:
                    req = dict(run.approval_request_json)
                    req["status"] = "rejected"
                    run.approval_request_json = req
                db.commit()

                emit_run_event(
                    db,
                    run_id=run_id,
                    event_type="research_stopped",
                    agent_name="Coordinator",
                    status="Rejected",
                    description=reason or "Research plan rejected by user.",
                )
                append_audit_log(
                    db,
                    session_id=run.session_id,
                    run_id=run_id,
                    event_type="approval_rejected",
                    detail=reason or "User rejected research plan.",
                    actor="user",
                )

            graph = build_research_graph(db, settings, saver)
            config = {"configurable": {"thread_id": run_id}}
            result = graph.invoke(
                Command(
                    resume={
                        "decision": decision,
                        "edited_plan": edited_plan,
                        "reason": reason,
                    }
                ),
                config=config,
            )

            db.expire_all()
            final_run = db.get(ResearchRun, run_id)
            if final_run and decision == "approve" and final_run.status not in {"stopped", "failed", "rejected"}:
                final_run.status = "completed"
                final_run.state_json = {
                    "report_id": result.get("report_id"),
                    "verified_claims": len(result.get("verified_claims") or []),
                    "conflicts": len(result.get("conflicts") or []),
                }
                db.commit()
    except Exception as exc:
        db.rollback()
        err_run = db.get(ResearchRun, run_id)
        if err_run and err_run.status not in {"stopped", "rejected"}:
            err_run.status = "failed"
            err_run.error_message = f"Workflow execution failed: {type(exc).__name__}"
            db.commit()
            emit_run_event(
                db,
                run_id=run_id,
                event_type="research_failed",
                agent_name="Coordinator",
                status="Failed",
                description=f"Research workflow failed ({type(exc).__name__}).",
            )
            append_audit_log(
                db,
                session_id=err_run.session_id,
                run_id=run_id,
                event_type="run_failed",
                detail=f"Workflow failed with {type(exc).__name__}.",
                actor="system",
            )
    finally:
        db.close()
