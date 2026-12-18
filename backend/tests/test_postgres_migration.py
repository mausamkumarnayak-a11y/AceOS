"""Automated tests for PostgreSQL config, Alembic baseline checks, and SQLite-to-PostgreSQL migration."""

from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import os
from pathlib import Path
import shutil
import sqlite3
from typing import Any

from alembic import command
from alembic.config import Config
from langgraph.checkpoint.base import BaseCheckpointSaver, CheckpointTuple
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.config import Settings, _normalize_database_url, to_psycopg_dsn
from app.db import Base, create_db_engine, init_db
from app.models import (
    AuditLog,
    Document,
    DocumentChunk,
    Flashcard,
    LearningNote,
    LearningProgress,
    QuizAttempt,
    ResearchQuestion,
    ResearchReport,
    ResearchRun,
    RunEvent,
    SourceCitation,
    StudyPlan,
    StudySession,
    StudyTask,
    VivaAnswer,
    VivaSession,
)
from app.schema_compat import SchemaCompatibilityError, safe_stamp_baseline, verify_schema_compatibility
from app.services.research.events import emit_run_event
from app.services.research.graph import resolve_checkpoint_target, resume_research_run, start_research_run
from scripts.migrate_sqlite_to_postgres import (
    ORM_MODELS_TOPOLOGICAL,
    migrate_checkpoints,
    run_migration,
)

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _alembic_cfg(db_url: str) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic").replace("%", "%%"))
    cfg.set_main_option("sqlalchemy.url", db_url.replace("%", "%%"))
    return cfg


def test_database_url_normalization_and_psycopg_dsn():
    assert (
        _normalize_database_url("postgres://u:p@aws-0.pooler.supabase.com:5432/postgres")
        == "postgresql+psycopg://u:p@aws-0.pooler.supabase.com:5432/postgres"
    )
    assert (
        _normalize_database_url("postgresql://u:p@aws-0.pooler.supabase.com:5432/postgres")
        == "postgresql+psycopg://u:p@aws-0.pooler.supabase.com:5432/postgres"
    )
    assert (
        to_psycopg_dsn("postgresql+psycopg://u:p@aws-0.pooler.supabase.com:5432/postgres")
        == "postgresql://u:p@aws-0.pooler.supabase.com:5432/postgres?sslmode=require"
    )
    assert (
        to_psycopg_dsn("postgresql+psycopg://u:p@localhost:5432/postgres")
        == "postgresql://u:p@localhost:5432/postgres"
    )
    assert (
        to_psycopg_dsn("postgresql+psycopg://u:p@aws-0.pooler.supabase.com:5432/postgres?sslmode=disable")
        == "postgresql+psycopg://u:p@aws-0.pooler.supabase.com:5432/postgres?sslmode=disable".replace(
            "+psycopg", ""
        )
    )


def test_resolve_checkpoint_target_switches_between_sqlite_and_postgres(tmp_path):
    sqlite_settings = Settings(
        database_url=f"sqlite:///{(tmp_path / 'orm.db').as_posix()}",
        cors_origins=["http://localhost:5173"],
        upload_dir=str(tmp_path / "uploads"),
        langgraph_checkpoint_db=str(tmp_path / "cp.db"),
    )
    assert resolve_checkpoint_target(sqlite_settings) == ("sqlite", str(tmp_path / "cp.db"))

    pg_settings = Settings(
        database_url="postgresql+psycopg://postgres.ref:secret@aws-0.pooler.supabase.com:5432/postgres",
        cors_origins=["http://localhost:5173"],
        upload_dir=str(tmp_path / "uploads"),
        langgraph_checkpoint_db=str(tmp_path / "cp.db"),
    )
    kind, target = resolve_checkpoint_target(pg_settings)
    assert kind == "postgres"
    assert target == (
        "postgresql://postgres.ref:secret@aws-0.pooler.supabase.com:5432/postgres?sslmode=require"
    )


def test_alembic_baseline_empty_existing_and_rejects_incompatible(tmp_path):
    # 1. Fresh empty DB gets all 17 tables via alembic upgrade head
    empty_path = tmp_path / "empty.db"
    empty_url = f"sqlite:///{empty_path.as_posix()}"
    command.upgrade(_alembic_cfg(empty_url), "head")

    eng_empty = create_db_engine(empty_url)
    try:
        verified = verify_schema_compatibility(eng_empty, require_all_tables=True)
        assert verified["tables"] == 17
    finally:
        eng_empty.dispose()

    # 2. Pre-existing compatible DB initialized outside Alembic can be verified + stamped safely
    existing_path = tmp_path / "existing.db"
    existing_url = f"sqlite:///{existing_path.as_posix()}"
    eng_existing = create_db_engine(existing_url)
    try:
        init_db(eng_existing)
        cfg_existing = _alembic_cfg(existing_url)
        safe_stamp_baseline(eng_existing, cfg_existing)
        command.upgrade(cfg_existing, "head")
    finally:
        eng_existing.dispose()

    # 3. Incompatible DB (missing required column) is rejected cleanly by BOTH stamp and upgrade
    bad_path = tmp_path / "bad.db"
    shutil.copy2(empty_path, bad_path)
    bad_url = f"sqlite:///{bad_path.as_posix()}"
    eng_bad = create_db_engine(bad_url)
    try:
        with eng_bad.begin() as conn:
            conn.execute(text("DELETE FROM alembic_version"))
            conn.execute(text("DROP INDEX ix_documents_sha256_hash"))
            conn.execute(text("ALTER TABLE documents DROP COLUMN sha256_hash"))

        cfg_bad = _alembic_cfg(bad_url)
        with pytest.raises(SchemaCompatibilityError):
            safe_stamp_baseline(eng_bad, cfg_bad)
        with pytest.raises(SchemaCompatibilityError):
            command.upgrade(cfg_bad, "head")
    finally:
        eng_bad.dispose()


def test_idempotent_migration_all_17_tables_checkpoints_and_paused_run_resume(tmp_path):
    src_db_path = tmp_path / "src_aceos.db"
    src_cp_path = tmp_path / "src_checkpoints.db"
    tgt_db_path = tmp_path / "tgt_aceos.db"
    tgt_cp_path = tmp_path / "tgt_checkpoints.db"

    src_engine = create_db_engine(f"sqlite:///{src_db_path.as_posix()}")
    init_db(src_engine)
    SrcSession = sessionmaker(bind=src_engine, autoflush=False, autocommit=False)
    settings = Settings(
        database_url=f"sqlite:///{src_db_path.as_posix()}",
        cors_origins=["http://localhost:5173"],
        upload_dir=str(tmp_path / "uploads"),
        langgraph_checkpoint_db=str(src_cp_path),
        nvidia_api_key="",
    )

    with SrcSession() as db:
        session = StudySession(
            id="sess-mig-1",
            device_id="dev-mig-1",
            subject="Distributed Systems",
            exam_date="2026-05-15",
            days_to_exam=10,
            study_hours_per_day=4.0,
            topic_prompt="Consensus, Raft, Paxos",
            language="English",
            selected_outputs=["Predicted questions", "Topic heatmap"],
        )
        db.add(session)
        doc = Document(
            id="doc-mig-1",
            session_id=session.id,
            kind="paper",
            title="DS_2024_PYQ.pdf",
            storage_ref="sess-mig-1/pyq.pdf",
            mime_type="application/pdf",
            paper_year=2024,
            extraction_status="completed",
        )
        db.add(doc)
        chunk = DocumentChunk(
            id="chunk-mig-1",
            document_id=doc.id,
            chunk_code="P2024-p1-c1",
            page_number=1,
            question_number="Q1",
            marks=10,
            chunk_order=0,
            content="Compare Raft leader election and safety invariants with Paxos quorum rules.",
        )
        db.add(chunk)
        run = ResearchRun(
            id="run-mig-1",
            session_id=session.id,
            goal="Analyze Distributed Systems exam patterns",
            status="pending",
            current_step=0,
            total_steps=7,
        )
        db.add(run)
        db.commit()

        # Run LangGraph up to human_approval interrupt so checkpoints + __interrupt__ writes exist
        start_research_run(
            db=db,
            session=session,
            run=run,
            settings=settings,
            checkpoint_db_path=str(src_cp_path),
        )

        # Populate remaining ORM tables so all 17 tables carry verified data
        completed_report = ResearchReport(
            id="rep-seed-1",
            session_id=session.id,
            run_id=run.id,
            subject=session.subject,
            stats_json={"sources": 1},
            summary_json=["Consensus dominates recent papers."],
            heatmap_json=[{"topic": "Raft", "level": "High"}],
            predicted_questions_json=[{"question": "Explain Raft safety.", "confidence": 82}],
            conflicts_json=[],
            open_questions_json=[],
            sources_catalog_json={"doc-mig-1": {"title": doc.title}},
            follow_ups_json=[],
        )
        db.add(completed_report)
        db.flush()
        db.add(
            SourceCitation(
                id="cit-mig-1",
                report_id=completed_report.id,
                document_id=doc.id,
                chunk_id=chunk.id,
                claim_id="C1",
                claim_title="Raft quorum requirement",
                snippet=chunk.content,
                location_label="p. 1",
            )
        )
        plan = StudyPlan(
            id="plan-mig-1",
            session_id=session.id,
            days_to_exam=10,
            daily_hours=4.0,
            readiness_score=55,
            focus_next_json=["Raft"],
            review_today_json=["Paxos"],
        )
        db.add(plan)
        db.flush()
        db.add(
            StudyTask(
                id="task-mig-1",
                study_plan_id=plan.id,
                day_label="Day 1",
                day_goal="Master Raft",
                is_today=True,
                topic="Raft",
                hours=2.0,
                priority="high",
                task_type="study",
                done=False,
                sort_order=0,
            )
        )
        db.add(
            QuizAttempt(
                id="quiz-mig-1",
                session_id=session.id,
                concept="Raft",
                question="What guarantees at most one leader per term?",
                selected_answer="Majority quorum vote",
                is_correct=True,
                confidence_pct=85,
                explanation="Election safety guarantees at most one leader per term.",
            )
        )
        db.add(
            LearningProgress(
                id="prog-mig-1",
                session_id=session.id,
                topic="Raft",
                mastery_score=80,
                forgotten_count=0,
                study_minutes=45,
                recorded_date=date(2026, 5, 1),
                confidence_pct=85,
                actual_score_pct=80,
            )
        )
        viva = VivaSession(
            id="viva-mig-1",
            session_id=session.id,
            status="active",
            current_index=0,
            total_questions=3,
            questions_json=[{"topic": "Raft", "question": "Define term numbers in Raft."}],
        )
        db.add(viva)
        db.flush()
        db.add(
            VivaAnswer(
                id="vans-mig-1",
                viva_session_id=viva.id,
                question_index=0,
                topic="Raft",
                citation_label="P2024-p1-c1",
                question_text="Define term numbers in Raft.",
                transcript="Monotonic logical clock epochs.",
                confidence_pct=80,
                score=88,
                good_points="Correct logical clock framing",
                missing_points="Split vote tie handling",
                model_answer="Terms act as logical clocks for leader elections.",
                feedback="Strong answer.",
                citations_json=[{"chunk_id": chunk.id}],
            )
        )
        db.add(
            Flashcard(
                id="fc-mig-1",
                session_id=session.id,
                topic="Raft",
                front_question="What is AppendEntries used for?",
                back_answer="Log replication and heartbeats.",
                status="known",
                review_count=1,
                source_chunk_id=chunk.id,
                source_title=doc.title,
            )
        )
        db.add(
            LearningNote(
                id="note-mig-1",
                session_id=session.id,
                topic="Raft",
                subtopic="Leader Election",
                title="Raft Election Invariants",
                summary="Requires majority quorum per term.",
                formulas_json=["Quorum = floor(N/2) + 1"],
                examples_json=["3-node cluster -> quorum 2"],
                citations_json=[{"chunk_id": chunk.id}],
            )
        )
        db.commit()

    src_engine.dispose()
    src_db_hash_before = hashlib.sha256(src_db_path.read_bytes()).hexdigest()
    src_cp_hash_before = hashlib.sha256(src_cp_path.read_bytes()).hexdigest()

    # Delete the dummy seed report just before testing resume on migrated DB? No, let's keep seed report
    # in a separate check or let reporter create a second report on resumed run — actually research_reports.run_id
    # is UNIQUE! So remove the dummy report/citation OR create a second run for full workflow resume.
    # Let's add a second PAUSED run (`run-mig-resume`) WITHOUT a report so we test BOTH all 17 tables AND resuming!
    src_engine2 = create_db_engine(f"sqlite:///{src_db_path.as_posix()}")
    SrcSession2 = sessionmaker(bind=src_engine2)
    with SrcSession2() as db2:
        sess2 = db2.get(StudySession, "sess-mig-1")
        paused_run = ResearchRun(
            id="run-mig-resume",
            session_id="sess-mig-1",
            goal="Resume test after migration",
            status="pending",
            current_step=0,
            total_steps=7,
        )
        db2.add(paused_run)
        db2.commit()
        start_research_run(
            db=db2,
            session=sess2,
            run=paused_run,
            settings=settings,
            checkpoint_db_path=str(src_cp_path),
        )
    src_engine2.dispose()

    src_db_hash_before = hashlib.sha256(src_db_path.read_bytes()).hexdigest()
    src_cp_hash_before = hashlib.sha256(src_cp_path.read_bytes()).hexdigest()

    # First migration run
    summary1 = run_migration(
        source_db_path=src_db_path,
        checkpoint_db_path=src_cp_path,
        target_database_url=f"sqlite:///{tgt_db_path.as_posix()}",
        target_checkpoint_url=str(tgt_cp_path),
    )
    assert summary1.alembic_action == "upgraded_empty_db"
    assert len(summary1.orm_counts) == 17
    for tbl_counts in summary1.orm_counts.values():
        assert tbl_counts["source"] >= 1
        assert tbl_counts["target"] == tbl_counts["source"]
    assert summary1.checkpoints_migrated > 0
    assert summary1.writes_migrated > 0
    assert summary1.verified_checkpoints == summary1.checkpoints_migrated

    # Source SQLite databases remain byte-for-byte untouched!
    assert hashlib.sha256(src_db_path.read_bytes()).hexdigest() == src_db_hash_before
    assert hashlib.sha256(src_cp_path.read_bytes()).hexdigest() == src_cp_hash_before

    # Verify task_path and namespace preservation in migrated writes
    src_cp_conn = sqlite3.connect(f"file:{src_cp_path.as_posix()}?mode=ro", uri=True)
    tgt_cp_conn = sqlite3.connect(str(tgt_cp_path))
    try:
        src_writes = sorted(
            src_cp_conn.execute(
                "SELECT thread_id, checkpoint_ns, checkpoint_id, task_id, task_path, channel FROM writes"
            ).fetchall()
        )
        tgt_writes = sorted(
            tgt_cp_conn.execute(
                "SELECT thread_id, checkpoint_ns, checkpoint_id, task_id, task_path, channel FROM writes"
            ).fetchall()
        )
        assert src_writes == tgt_writes
    finally:
        src_cp_conn.close()
        tgt_cp_conn.close()

    # Second migration run must be strictly idempotent
    summary2 = run_migration(
        source_db_path=src_db_path,
        checkpoint_db_path=src_cp_path,
        target_database_url=f"sqlite:///{tgt_db_path.as_posix()}",
        target_checkpoint_url=str(tgt_cp_path),
    )
    assert summary2.alembic_action == "verified_and_stamped_existing_db"
    assert all(counts["inserted"] == 0 for counts in summary2.orm_counts.values())
    assert summary2.checkpoints_migrated == 0
    assert summary2.checkpoints_skipped_existing == summary1.checkpoints_migrated
    assert summary2.writes_migrated == 0

    # Resume the migrated paused run against the TARGET DB and TARGET checkpointer!
    tgt_engine = create_db_engine(f"sqlite:///{tgt_db_path.as_posix()}")
    TgtSession = sessionmaker(bind=tgt_engine, autoflush=False, autocommit=False)
    tgt_settings = Settings(
        database_url=f"sqlite:///{tgt_db_path.as_posix()}",
        cors_origins=["http://localhost:5173"],
        upload_dir=str(tmp_path / "uploads"),
        langgraph_checkpoint_db=str(tgt_cp_path),
        nvidia_api_key="",
    )
    resume_research_run(
        session_factory=TgtSession,
        run_id="run-mig-resume",
        decision="approve",
        settings=tgt_settings,
        checkpoint_db_path=str(tgt_cp_path),
    )

    with TgtSession() as tgt_db:
        resumed_run = tgt_db.get(ResearchRun, "run-mig-resume")
        assert resumed_run is not None
        assert resumed_run.status == "completed"
        rep = tgt_db.query(ResearchReport).filter(ResearchReport.run_id == "run-mig-resume").first()
        assert rep is not None
        ev_seqs = [
            e.seq
            for e in tgt_db.query(RunEvent)
            .filter(RunEvent.run_id == "run-mig-resume")
            .order_by(RunEvent.seq.asc())
            .all()
        ]
        assert ev_seqs == list(range(1, len(ev_seqs) + 1))
    tgt_engine.dispose()


def test_migrate_checkpoints_preserves_task_path_parent_config_and_blob_versions(tmp_path):
    """Verify put() receives parent_config + channel_versions and put_writes() receives task_id + task_path."""
    from langgraph.checkpoint.sqlite import SqliteSaver

    cp_path = tmp_path / "src.db"
    conn = sqlite3.connect(str(cp_path))
    saver = SqliteSaver(conn)
    saver.setup()

    c1_cfg = saver.put(
        {"configurable": {"thread_id": "t-1", "checkpoint_ns": "ns-sub"}},
        {
            "v": 1,
            "id": "cp-1",
            "ts": "2026-01-01T00:00:00+00:00",
            "channel_values": {"plan": [{"step": 1}], "goal": "Test"},
            "channel_versions": {"plan": 1, "goal": 1},
            "versions_seen": {},
            "pending_sends": [],
        },
        {"source": "loop", "step": 0},
        {"plan": 1, "goal": 1},
    )
    c2_cfg = saver.put(
        c1_cfg,
        {
            "v": 1,
            "id": "cp-2",
            "ts": "2026-01-01T00:01:00+00:00",
            "channel_values": {"plan": [{"step": 1}], "goal": "Test"},
            "channel_versions": {"plan": 1, "goal": 1},
            "versions_seen": {},
            "pending_sends": [],
        },
        {"source": "loop", "step": 1},
        {"plan": 1, "goal": 1},
    )
    saver.put_writes(
        c2_cfg,
        [("__interrupt__", [{"run_id": "t-1"}]), ("goal", "Test")],
        task_id="task-abc",
        task_path="~__pregel_pull, human_approval",
    )
    conn.close()

    class _RecordingTargetSaver(BaseCheckpointSaver):
        def __init__(self):
            super().__init__()
            self.setup_called = False
            self.stored: dict[tuple[str, str, str], CheckpointTuple] = {}
            self.put_calls: list[tuple[dict, dict, dict]] = []
            self.write_calls: list[tuple[str, list[tuple[str, Any]], str, str]] = []

        def setup(self):
            self.setup_called = True

        def get_tuple(self, config):
            cfg = config["configurable"]
            return self.stored.get(
                (str(cfg["thread_id"]), str(cfg.get("checkpoint_ns", "")), str(cfg.get("checkpoint_id", "")))
            )

        def put(self, config, checkpoint, metadata, new_versions):
            self.put_calls.append((config, checkpoint, new_versions))
            cfg = config["configurable"]
            tid = str(cfg["thread_id"])
            ns = str(cfg.get("checkpoint_ns", ""))
            parent_id = cfg.get("checkpoint_id")
            out_cfg = {"configurable": {"thread_id": tid, "checkpoint_ns": ns, "checkpoint_id": checkpoint["id"]}}
            parent_cfg = (
                {"configurable": {"thread_id": tid, "checkpoint_ns": ns, "checkpoint_id": parent_id}}
                if parent_id
                else None
            )
            self.stored[(tid, ns, checkpoint["id"])] = CheckpointTuple(
                config=out_cfg,
                checkpoint=checkpoint,
                metadata=metadata,
                parent_config=parent_cfg,
                pending_writes=[],
            )
            return out_cfg

        def put_writes(self, config, writes, task_id, task_path=""):
            self.write_calls.append((config["configurable"]["checkpoint_id"], list(writes), task_id, task_path))

    rec = _RecordingTargetSaver()
    ro_conn = sqlite3.connect(f"file:{cp_path.as_posix()}?mode=ro", uri=True)
    try:
        stats = migrate_checkpoints(ro_conn, rec)
    finally:
        ro_conn.close()

    assert rec.setup_called is True
    assert stats["checkpoints_migrated"] == 2
    assert stats["writes_migrated"] == 2
    # Parent cp-1 written before child cp-2 with parent_config preserved
    assert [c[1]["id"] for c in rec.put_calls] == ["cp-1", "cp-2"]
    assert rec.put_calls[0][0]["configurable"]["checkpoint_ns"] == "ns-sub"
    assert "checkpoint_id" not in rec.put_calls[0][0]["configurable"]
    assert rec.put_calls[1][0]["configurable"]["checkpoint_id"] == "cp-1"
    assert rec.put_calls[0][2] == {"plan": 1, "goal": 1}
    # put_writes preserved task_id, task_path, and separated __interrupt__ from normal writes
    assert len(rec.write_calls) == 2
    assert all(call[2] == "task-abc" and call[3] == "~__pregel_pull, human_approval" for call in rec.write_calls)
    assert rec.write_calls[0][1][0][0] == "__interrupt__"
    assert rec.write_calls[1][1] == [("goal", "Test")]


@pytest.mark.skipif(
    not os.getenv("TEST_SUPABASE_DATABASE_URL"),
    reason="Set TEST_SUPABASE_DATABASE_URL to run live Supabase PostgreSQL integration tests.",
)
def test_live_supabase_postgres_integration():
    """Verify connectivity, Alembic schema check, ORM CRUD/event locking, and PostgresSaver."""
    from langgraph.checkpoint.postgres import PostgresSaver

    raw_url = os.environ["TEST_SUPABASE_DATABASE_URL"]
    norm_url = _normalize_database_url(raw_url)
    pg_dsn = to_psycopg_dsn(norm_url, default_sslmode="require")

    engine = create_db_engine(norm_url)
    try:
        with engine.connect() as conn:
            assert conn.execute(text("SELECT 1")).scalar() == 1

        cfg = _alembic_cfg(norm_url)
        command.upgrade(cfg, "head")
        verified = verify_schema_compatibility(engine, require_all_tables=True)
        assert verified["tables"] == 17

        SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
        test_sid = f"pg-live-{os.getpid()}"
        with SessionLocal() as db:
            sess = StudySession(id=test_sid, device_id="dev-pg-live", subject="PG Integration")
            run = ResearchRun(id=f"{test_sid}-run", session_id=test_sid, goal="Live PG check")
            db.add_all([sess, run])
            db.commit()
            emit_run_event(
                db,
                run_id=run.id,
                event_type="research_started",
                agent_name="Coordinator",
                status="OK",
                description="Live Supabase check",
            )
            db.commit()
            # Clean up synthetic test records without touching migrated production rows
            db.delete(sess)
            db.commit()

        with PostgresSaver.from_conn_string(pg_dsn) as saver:
            saver.setup()
            cfg_cp = saver.put(
                {"configurable": {"thread_id": f"{test_sid}-cp", "checkpoint_ns": ""}},
                {
                    "v": 1,
                    "id": "pg-cp-1",
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "channel_values": {"goal": "Live PG"},
                    "channel_versions": {"goal": 1},
                    "versions_seen": {},
                    "pending_sends": [],
                },
                {"source": "input", "step": 0},
                {"goal": 1},
            )
            saver.put_writes(
                cfg_cp,
                [("goal", "Live PG")],
                task_id="task-live",
                task_path="~__pregel_pull, __start__",
            )
            loaded = saver.get_tuple(cfg_cp)
            assert loaded is not None
            assert loaded.checkpoint["channel_values"]["goal"] == "Live PG"
    finally:
        engine.dispose()
