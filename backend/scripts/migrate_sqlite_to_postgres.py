"""Idempotent SQLite-to-PostgreSQL migrator for AceOS (ORM tables + LangGraph checkpoints).

Safely reads from SQLite in read-only mode without modifying or deleting the source
SQLite databases (`backend/aceos.db` and `backend/aceos_checkpoints.db`) or uploaded
files in `backend/uploads/`.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import sys
from typing import Any

# Ensure `backend/` is importable when running as `python scripts/migrate_sqlite_to_postgres.py`
BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from alembic import command
from alembic.config import Config
from langgraph.checkpoint.base import BaseCheckpointSaver, CheckpointTuple, WRITES_IDX_MAP
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.sqlite import SqliteSaver
from sqlalchemy import Engine, func, inspect as sa_inspect, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.config import _normalize_database_url, to_psycopg_dsn
from app.db import Base, create_db_engine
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

# Exact FK topological order across all 17 AceOS ORM models
ORM_MODELS_TOPOLOGICAL: tuple[type[Any], ...] = (
    StudySession,
    Document,
    DocumentChunk,
    ResearchRun,
    ResearchQuestion,
    ResearchReport,
    SourceCitation,
    AuditLog,
    RunEvent,
    StudyPlan,
    StudyTask,
    QuizAttempt,
    LearningProgress,
    VivaSession,
    VivaAnswer,
    Flashcard,
    LearningNote,
)


@dataclass
class MigrationSummary:
    target_display_url: str
    alembic_action: str = "none"
    orm_counts: dict[str, dict[str, int]] = field(default_factory=dict)
    checkpoints_migrated: int = 0
    checkpoints_skipped_existing: int = 0
    writes_migrated: int = 0
    writes_skipped_existing: int = 0
    verified_fk_checks: int = 0
    verified_json_samples: int = 0
    verified_checkpoints: int = 0
    errors: list[str] = field(default_factory=list)


def open_sqlite_readonly_conn(db_path: Path) -> sqlite3.Connection:
    """Open a SQLite file in strict read-only URI mode so source files cannot be altered."""
    resolved = db_path.resolve()
    if not resolved.exists():
        raise FileNotFoundError(f"Source SQLite database not found: {resolved}")
    uri = f"file:{resolved.as_posix()}?mode=ro"
    return sqlite3.connect(uri, uri=True, check_same_thread=False)


def open_sqlite_readonly_engine(db_path: Path) -> Engine:
    """Create a SQLAlchemy engine backed by a strict read-only SQLite URI connection."""
    from sqlalchemy import create_engine

    return create_engine(
        "sqlite://",
        creator=lambda: open_sqlite_readonly_conn(db_path),
        pool_pre_ping=True,
    )


def _normalize_row_value(col_name: str, col_type: Any, value: Any, nullable: bool, default_val: Any) -> Any:
    if value is None and nullable is False and default_val is not None:
        # Defensive fallback for legacy additive columns if any row ever held None
        if hasattr(default_val, "arg") and not callable(default_val.arg):
            value = default_val.arg
    if isinstance(value, datetime) and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _extract_row_dict(model: type[Any], obj: Any) -> dict[str, Any]:
    data: dict[str, Any] = {}
    for col in model.__table__.columns:
        val = getattr(obj, col.name)
        data[col.name] = _normalize_row_value(
            col.name, col.type, val, bool(col.nullable), col.default
        )
    return data


def _insert_ignore_statement(dialect_name: str, table: Any, row_dicts: list[dict[str, Any]]):
    if dialect_name == "postgresql":
        return pg_insert(table).values(row_dicts).on_conflict_do_nothing()
    if dialect_name == "sqlite":
        return sqlite_insert(table).values(row_dicts).on_conflict_do_nothing()
    raise RuntimeError(f"Unsupported target dialect for idempotent insert: {dialect_name}")


def ensure_target_schema_ready(target_engine: Engine, alembic_ini_path: Path | None = None) -> str:
    """Ensure target database has compatible baseline schema (never overwriting or skipping mismatches)."""
    cfg_path = alembic_ini_path or (BACKEND_DIR / "alembic.ini")
    cfg = Config(str(cfg_path))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic").replace("%", "%%"))
    cfg.set_main_option(
        "sqlalchemy.url",
        target_engine.url.render_as_string(hide_password=False).replace("%", "%%"),
    )

    expected_tables = {m.__tablename__ for m in ORM_MODELS_TOPOLOGICAL}
    existing_tables = set(sa_inspect(target_engine).get_table_names()) & expected_tables

    if not existing_tables:
        command.upgrade(cfg, "head")
        return "upgraded_empty_db"

    if existing_tables != expected_tables:
        missing = sorted(expected_tables - existing_tables)
        raise SchemaCompatibilityError(
            f"Target database has partial AceOS tables; missing: {missing}"
        )

    # Strictly verify compatibility before stamping or writing any rows.
    safe_stamp_baseline(target_engine, cfg)
    return "verified_and_stamped_existing_db"


def migrate_orm_data(
    source_engine: Engine,
    target_engine: Engine,
    *,
    dry_run: bool = False,
) -> dict[str, dict[str, int]]:
    """Idempotently migrate all 17 AceOS ORM tables in FK topological order within a transaction."""
    SrcSession = sessionmaker(bind=source_engine, autoflush=False, autocommit=False)
    stats: dict[str, dict[str, int]] = {}
    dialect_name = target_engine.dialect.name

    with SrcSession() as src_db:
        all_table_rows: list[tuple[type[Any], list[dict[str, Any]]]] = []
        for model in ORM_MODELS_TOPOLOGICAL:
            objs = src_db.query(model).all()
            rows = [_extract_row_dict(model, obj) for obj in objs]
            all_table_rows.append((model, rows))

    if dry_run:
        with target_engine.connect() as conn:
            inspector_tables = set(sa_inspect(conn).get_table_names())
            for model, rows in all_table_rows:
                table_name = model.__tablename__
                tgt_count = 0
                if table_name in inspector_tables:
                    tgt_count = int(conn.execute(select(func.count()).select_from(model.__table__)).scalar() or 0)
                stats[table_name] = {
                    "source": len(rows),
                    "inserted": 0,
                    "skipped_existing": 0,
                    "target_before": tgt_count,
                }
        return stats

    with target_engine.begin() as conn:
        for model, rows in all_table_rows:
            table_name = model.__tablename__
            table = model.__table__
            before_count = int(conn.execute(select(func.count()).select_from(table)).scalar() or 0)
            inserted = 0
            if rows:
                # Batch inserts cleanly inside the single transaction
                batch_size = 250
                for start in range(0, len(rows), batch_size):
                    batch = rows[start : start + batch_size]
                    stmt = _insert_ignore_statement(dialect_name, table, batch)
                    result = conn.execute(stmt)
                    if result.rowcount is not None and result.rowcount >= 0:
                        inserted += int(result.rowcount)
            after_count = int(conn.execute(select(func.count()).select_from(table)).scalar() or 0)
            actual_inserted = max(inserted, after_count - before_count)
            stats[table_name] = {
                "source": len(rows),
                "inserted": actual_inserted,
                "skipped_existing": max(0, len(rows) - actual_inserted),
                "target": after_count,
            }

    return stats


def _toposort_checkpoint_tuples(tuples: list[CheckpointTuple]) -> list[CheckpointTuple]:
    """Order checkpoints parent-before-child per (thread_id, checkpoint_ns)."""
    groups: dict[tuple[str, str], list[CheckpointTuple]] = defaultdict(list)
    for tup in tuples:
        cfg = tup.config["configurable"]
        groups[(str(cfg["thread_id"]), str(cfg.get("checkpoint_ns", "")))].append(tup)

    ordered: list[CheckpointTuple] = []
    for _key in sorted(groups.keys()):
        group = groups[_key]
        by_id = {t.checkpoint["id"]: t for t in group}
        children: dict[str | None, list[CheckpointTuple]] = defaultdict(list)
        roots: list[CheckpointTuple] = []

        for tup in group:
            parent_id = (
                tup.parent_config.get("configurable", {}).get("checkpoint_id")
                if tup.parent_config
                else None
            )
            if parent_id and parent_id in by_id:
                children[parent_id].append(tup)
            else:
                roots.append(tup)

        roots.sort(key=lambda t: t.checkpoint["id"])
        for ch_list in children.values():
            ch_list.sort(key=lambda t: t.checkpoint["id"])

        visited: set[str] = set()
        queue = list(roots)
        while queue:
            curr = queue.pop(0)
            cid = curr.checkpoint["id"]
            if cid in visited:
                continue
            visited.add(cid)
            ordered.append(curr)
            queue = sorted(queue + children.get(cid, []), key=lambda t: t.checkpoint["id"])

        # Defensive append for any disconnected items
        for tup in sorted(group, key=lambda t: t.checkpoint["id"]):
            if tup.checkpoint["id"] not in visited:
                ordered.append(tup)

    return ordered


def _read_sqlite_writes_for_checkpoint(
    src_conn: sqlite3.Connection,
    serde: Any,
    thread_id: str,
    checkpoint_ns: str,
    checkpoint_id: str,
) -> list[tuple[str, str, int, str, Any]]:
    """Read raw writes from SQLite preserving task_id, task_path, idx order, channel, and deserialized value."""
    rows = src_conn.execute(
        """
        SELECT task_id, task_path, idx, channel, type, value
        FROM writes
        WHERE thread_id = ? AND checkpoint_ns = ? AND checkpoint_id = ?
        ORDER BY idx ASC, rowid ASC
        """,
        (thread_id, checkpoint_ns, checkpoint_id),
    ).fetchall()
    decoded: list[tuple[str, str, int, str, Any]] = []
    for task_id, task_path, idx, channel, val_type, val_bytes in rows:
        value = serde.loads_typed((val_type, val_bytes))
        decoded.append((str(task_id), str(task_path or ""), int(idx), str(channel), value))
    return decoded


def migrate_checkpoints(
    src_cp_conn: sqlite3.Connection,
    target_saver: BaseCheckpointSaver,
    *,
    dry_run: bool = False,
) -> dict[str, int]:
    """Migrate LangGraph checkpoints, blobs, parent links, namespaces, and pending writes."""
    src_saver = SqliteSaver(src_cp_conn)
    raw_tuples = list(src_saver.list(None))
    ordered_tuples = _toposort_checkpoint_tuples(raw_tuples)

    summary = {
        "source_checkpoints": len(ordered_tuples),
        "checkpoints_migrated": 0,
        "checkpoints_skipped_existing": 0,
        "writes_migrated": 0,
        "writes_skipped_existing": 0,
    }
    if dry_run:
        return summary

    target_saver.setup()

    for tup in ordered_tuples:
        cfg = tup.config["configurable"]
        thread_id = str(cfg["thread_id"])
        checkpoint_ns = str(cfg.get("checkpoint_ns", ""))
        checkpoint_id = str(cfg["checkpoint_id"])

        lookup_config = {
            "configurable": {
                "thread_id": thread_id,
                "checkpoint_ns": checkpoint_ns,
                "checkpoint_id": checkpoint_id,
            }
        }
        existing_tuple = target_saver.get_tuple(lookup_config)

        if existing_tuple is not None:
            summary["checkpoints_skipped_existing"] += 1
            saved_config = existing_tuple.config
            existing_write_keys = {
                (tid, ch)
                for tid, ch, _val in (existing_tuple.pending_writes or ())
            }
        else:
            put_config: dict[str, Any] = {
                "configurable": {
                    "thread_id": thread_id,
                    "checkpoint_ns": checkpoint_ns,
                }
            }
            if tup.parent_config and tup.parent_config.get("configurable", {}).get("checkpoint_id"):
                put_config["configurable"]["checkpoint_id"] = str(
                    tup.parent_config["configurable"]["checkpoint_id"]
                )

            channel_versions = dict(tup.checkpoint.get("channel_versions") or {})
            # Ensure every complex channel value has a version key so PostgresSaver persists it to checkpoint_blobs.
            for ch_name, ch_val in (tup.checkpoint.get("channel_values") or {}).items():
                if ch_val is not None and not isinstance(ch_val, (str, int, float, bool)):
                    channel_versions.setdefault(ch_name, "1")

            saved_config = target_saver.put(
                put_config,
                tup.checkpoint,
                tup.metadata,
                channel_versions,
            )
            summary["checkpoints_migrated"] += 1
            existing_write_keys = set()

        write_rows = _read_sqlite_writes_for_checkpoint(
            src_cp_conn,
            src_saver.serde,
            thread_id,
            checkpoint_ns,
            checkpoint_id,
        )
        if not write_rows:
            continue

        grouped: dict[tuple[str, str], list[tuple[int, str, Any]]] = defaultdict(list)
        for task_id, task_path, idx, channel, value in write_rows:
            grouped[(task_id, task_path)].append((idx, channel, value))

        for (task_id, task_path), items in grouped.items():
            # Split WRITES_IDX_MAP special channels (__interrupt__, __resume__, etc.) from sequential writes
            # so PostgresSaver.put_writes chooses UPSERT vs INSERT identically to runtime behavior.
            items_sorted = sorted(items, key=lambda x: x[0])
            special = [(ch, val) for _idx, ch, val in items_sorted if ch in WRITES_IDX_MAP]
            normal = [(ch, val) for _idx, ch, val in items_sorted if ch not in WRITES_IDX_MAP]

            if special:
                if existing_tuple is not None and all((task_id, ch) in existing_write_keys for ch, _ in special):
                    summary["writes_skipped_existing"] += len(special)
                else:
                    target_saver.put_writes(saved_config, special, task_id=task_id, task_path=task_path)
                    summary["writes_migrated"] += len(special)

            if normal:
                if existing_tuple is not None and all((task_id, ch) in existing_write_keys for ch, _ in normal):
                    summary["writes_skipped_existing"] += len(normal)
                else:
                    target_saver.put_writes(saved_config, normal, task_id=task_id, task_path=task_path)
                    summary["writes_migrated"] += len(normal)

    return summary


def verify_migrated_data(
    source_engine: Engine,
    target_engine: Engine,
    src_cp_conn: sqlite3.Connection,
    target_saver: BaseCheckpointSaver,
) -> dict[str, int]:
    """Verify row counts for all 17 ORM tables, FK relationships, JSON payloads, and checkpoints."""
    SrcSession = sessionmaker(bind=source_engine)
    TgtSession = sessionmaker(bind=target_engine)

    with SrcSession() as src_db, TgtSession() as tgt_db:
        # 1. Row counts across all 17 tables
        for model in ORM_MODELS_TOPOLOGICAL:
            s_count = int(src_db.query(func.count()).select_from(model).scalar() or 0)
            t_count = int(tgt_db.query(func.count()).select_from(model).scalar() or 0)
            if t_count < s_count:
                raise RuntimeError(
                    f"Row count verification failed for {model.__tablename__}: "
                    f"source={s_count}, target={t_count}"
                )

        # 2. Foreign-key integrity checks on target
        fk_checks = [
            (Document, Document.session_id, StudySession.id, False),
            (DocumentChunk, DocumentChunk.document_id, Document.id, False),
            (ResearchRun, ResearchRun.session_id, StudySession.id, False),
            (ResearchQuestion, ResearchQuestion.session_id, StudySession.id, False),
            (ResearchReport, ResearchReport.run_id, ResearchRun.id, False),
            (SourceCitation, SourceCitation.report_id, ResearchReport.id, False),
            (AuditLog, AuditLog.session_id, StudySession.id, False),
            (RunEvent, RunEvent.run_id, ResearchRun.id, False),
            (StudyPlan, StudyPlan.session_id, StudySession.id, False),
            (StudyTask, StudyTask.study_plan_id, StudyPlan.id, False),
            (QuizAttempt, QuizAttempt.session_id, StudySession.id, False),
            (LearningProgress, LearningProgress.session_id, StudySession.id, False),
            (VivaSession, VivaSession.session_id, StudySession.id, False),
            (VivaAnswer, VivaAnswer.viva_session_id, VivaSession.id, False),
            (Flashcard, Flashcard.session_id, StudySession.id, False),
            (LearningNote, LearningNote.session_id, StudySession.id, False),
        ]
        verified_fks = 0
        for child_model, fk_col, parent_pk, nullable in fk_checks:
            parent_ids = {row[0] for row in tgt_db.query(parent_pk).all()}
            child_vals = [row[0] for row in tgt_db.query(fk_col).all()]
            for val in child_vals:
                if val is None and nullable:
                    continue
                if val not in parent_ids:
                    raise RuntimeError(
                        f"FK integrity check failed on {child_model.__tablename__}: "
                        f"orphan parent id {val!r}"
                    )
            verified_fks += 1

        # 3. Representative JSON field equality check
        json_samples = 0
        for s_sess in src_db.query(StudySession).all():
            t_sess = tgt_db.get(StudySession, s_sess.id)
            if not t_sess or t_sess.selected_outputs != s_sess.selected_outputs:
                raise RuntimeError(f"JSON mismatch in StudySession {s_sess.id}")
            json_samples += 1

        for s_run in src_db.query(ResearchRun).all():
            t_run = tgt_db.get(ResearchRun, s_run.id)
            if (
                not t_run
                or t_run.events_json != s_run.events_json
                or t_run.approval_request_json != s_run.approval_request_json
                or t_run.state_json != s_run.state_json
            ):
                raise RuntimeError(f"JSON mismatch in ResearchRun {s_run.id}")
            json_samples += 1

        for s_rep in src_db.query(ResearchReport).all():
            t_rep = tgt_db.get(ResearchReport, s_rep.id)
            if (
                not t_rep
                or t_rep.stats_json != s_rep.stats_json
                or t_rep.heatmap_json != s_rep.heatmap_json
                or t_rep.predicted_questions_json != s_rep.predicted_questions_json
            ):
                raise RuntimeError(f"JSON mismatch in ResearchReport {s_rep.id}")
            json_samples += 1

    # 4. LangGraph checkpoint, parent link, namespace, blob, and pending write verification
    src_saver = SqliteSaver(src_cp_conn)
    verified_cps = 0
    for src_tup in src_saver.list(None):
        cfg = src_tup.config["configurable"]
        tgt_tup = target_saver.get_tuple(
            {
                "configurable": {
                    "thread_id": str(cfg["thread_id"]),
                    "checkpoint_ns": str(cfg.get("checkpoint_ns", "")),
                    "checkpoint_id": str(cfg["checkpoint_id"]),
                }
            }
        )
        if tgt_tup is None:
            raise RuntimeError(
                f"Missing migrated checkpoint thread={cfg['thread_id']} id={cfg['checkpoint_id']}"
            )

        src_parent = (
            src_tup.parent_config.get("configurable", {}).get("checkpoint_id")
            if src_tup.parent_config
            else None
        )
        tgt_parent = (
            tgt_tup.parent_config.get("configurable", {}).get("checkpoint_id")
            if tgt_tup.parent_config
            else None
        )
        if src_parent != tgt_parent:
            raise RuntimeError(
                f"Parent checkpoint mismatch for {cfg['checkpoint_id']}: {src_parent} != {tgt_parent}"
            )

        if tgt_tup.checkpoint.get("channel_values") != src_tup.checkpoint.get("channel_values"):
            raise RuntimeError(
                f"Checkpoint channel_values mismatch for thread={cfg['thread_id']} id={cfg['checkpoint_id']}"
            )

        expected_writes = sorted(
            (str(tid), str(ch))
            for tid, ch, _ in (src_tup.pending_writes or ())
        )
        actual_writes = sorted(
            (str(tid), str(ch))
            for tid, ch, _ in (tgt_tup.pending_writes or ())
        )
        if expected_writes != actual_writes:
            raise RuntimeError(
                f"Pending writes mismatch for {cfg['checkpoint_id']}: "
                f"expected={expected_writes}, actual={actual_writes}"
            )
        verified_cps += 1

    return {
        "verified_fk_checks": verified_fks,
        "verified_json_samples": json_samples,
        "verified_checkpoints": verified_cps,
    }


def run_migration(
    *,
    source_db_path: Path,
    checkpoint_db_path: Path,
    target_database_url: str,
    target_checkpoint_url: str | None = None,
    dry_run: bool = False,
    verify_only: bool = False,
) -> MigrationSummary:
    """Execute end-to-end idempotent migration from SQLite to PostgreSQL."""
    normalized_target = _normalize_database_url(target_database_url)
    display_url = make_url(normalized_target).render_as_string(hide_password=True)
    summary = MigrationSummary(target_display_url=display_url)

    src_engine = open_sqlite_readonly_engine(source_db_path)
    src_cp_conn = open_sqlite_readonly_conn(checkpoint_db_path)
    tgt_engine = create_db_engine(normalized_target)

    cp_target_raw = target_checkpoint_url or normalized_target
    is_pg_cp = cp_target_raw.startswith(("postgres://", "postgresql://", "postgresql+psycopg://"))

    try:
        if not verify_only and not dry_run:
            summary.alembic_action = ensure_target_schema_ready(tgt_engine)

        if not verify_only:
            summary.orm_counts = migrate_orm_data(src_engine, tgt_engine, dry_run=dry_run)

        def _with_saver(saver: BaseCheckpointSaver) -> None:
            if not verify_only:
                cp_stats = migrate_checkpoints(src_cp_conn, saver, dry_run=dry_run)
                summary.checkpoints_migrated = cp_stats["checkpoints_migrated"]
                summary.checkpoints_skipped_existing = cp_stats["checkpoints_skipped_existing"]
                summary.writes_migrated = cp_stats["writes_migrated"]
                summary.writes_skipped_existing = cp_stats["writes_skipped_existing"]

            if not dry_run:
                v_stats = verify_migrated_data(src_engine, tgt_engine, src_cp_conn, saver)
                summary.verified_fk_checks = v_stats["verified_fk_checks"]
                summary.verified_json_samples = v_stats["verified_json_samples"]
                summary.verified_checkpoints = v_stats["verified_checkpoints"]

        if is_pg_cp:
            cp_dsn = to_psycopg_dsn(cp_target_raw, default_sslmode="require")
            with PostgresSaver.from_conn_string(cp_dsn) as pg_saver:
                _with_saver(pg_saver)
        else:
            tgt_cp_conn = sqlite3.connect(cp_target_raw, check_same_thread=False)
            try:
                _with_saver(SqliteSaver(tgt_cp_conn))
            finally:
                tgt_cp_conn.close()

        return summary
    finally:
        src_cp_conn.close()
        src_engine.dispose()
        tgt_engine.dispose()


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Idempotently migrate AceOS SQLite databases to Supabase PostgreSQL."
    )
    parser.add_argument(
        "--source-db",
        type=Path,
        default=BACKEND_DIR / "aceos.db",
        help="Path to source SQLite ORM database (default: backend/aceos.db).",
    )
    parser.add_argument(
        "--checkpoint-db",
        type=Path,
        default=BACKEND_DIR / "aceos_checkpoints.db",
        help="Path to source SQLite LangGraph checkpoint DB (default: backend/aceos_checkpoints.db).",
    )
    parser.add_argument(
        "--target-url",
        default="",
        help="Target PostgreSQL URL (defaults to TARGET_DATABASE_URL or DATABASE_URL env var).",
    )
    parser.add_argument(
        "--checkpoint-target-url",
        default="",
        help="Optional target checkpoint URL (defaults to target-url).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Inspect source row/checkpoint counts without modifying the target database.",
    )
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="Only run post-migration verification against target database.",
    )
    parser.add_argument(
        "--allow-non-postgres-target",
        action="store_true",
        help="Allow non-PostgreSQL target URLs (intended only for automated local tests).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    raw_target = (
        args.target_url
        or os.getenv("TARGET_DATABASE_URL", "")
        or os.getenv("DATABASE_URL", "")
    ).strip()
    if not raw_target:
        parser.error("Target database URL is required via --target-url, TARGET_DATABASE_URL, or DATABASE_URL.")

    normalized_target = _normalize_database_url(raw_target)
    if not args.allow_non_postgres_target and not normalized_target.startswith("postgresql+psycopg://"):
        parser.error(
            "Target URL must point to PostgreSQL (postgres:// or postgresql+psycopg://). "
            "Pass --allow-non-postgres-target only in automated tests."
        )

    summary = run_migration(
        source_db_path=args.source_db,
        checkpoint_db_path=args.checkpoint_db,
        target_database_url=normalized_target,
        target_checkpoint_url=args.checkpoint_target_url.strip() or None,
        dry_run=args.dry_run,
        verify_only=args.verify_only,
    )
    print(
        json.dumps(
            {
                "target": summary.target_display_url,
                "alembic_action": summary.alembic_action,
                "orm_counts": summary.orm_counts,
                "checkpoints_migrated": summary.checkpoints_migrated,
                "checkpoints_skipped_existing": summary.checkpoints_skipped_existing,
                "writes_migrated": summary.writes_migrated,
                "writes_skipped_existing": summary.writes_skipped_existing,
                "verified_fk_checks": summary.verified_fk_checks,
                "verified_json_samples": summary.verified_json_samples,
                "verified_checkpoints": summary.verified_checkpoints,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
