"""Schema compatibility verification for safe Alembic baseline and DB migrations."""

from __future__ import annotations

from sqlalchemy import (
    JSON,
    Boolean,
    Connection,
    Date,
    DateTime,
    Engine,
    Float,
    Integer,
    String,
    Text,
    inspect as sa_inspect,
    text,
)
from sqlalchemy.sql.type_api import TypeEngine


class SchemaCompatibilityError(RuntimeError):
    """Raised when an existing database schema does not match AceOS ORM models."""


def _type_family(col_type: TypeEngine | object) -> str:
    """Map SQLAlchemy or reflected dialect types into portable compatibility families."""
    if isinstance(col_type, Boolean):
        return "boolean"
    if isinstance(col_type, DateTime):
        return "datetime"
    if isinstance(col_type, Date):
        return "date"
    if isinstance(col_type, Integer):
        return "integer"
    if isinstance(col_type, Float):
        return "float"
    if isinstance(col_type, JSON):
        return "json"
    if isinstance(col_type, (Text, String)):
        return "string"

    raw = str(col_type).upper()
    if "BOOL" in raw:
        return "boolean"
    if "TIMESTAMP" in raw or "DATETIME" in raw:
        return "datetime"
    if raw == "DATE" or raw.startswith("DATE"):
        return "date"
    if "INT" in raw:
        return "integer"
    if any(tok in raw for tok in ("FLOAT", "DOUBLE", "REAL", "NUMERIC", "DECIMAL")):
        return "float"
    if "JSON" in raw:
        return "json"
    if any(tok in raw for tok in ("CHAR", "TEXT", "STRING", "CLOB")):
        return "string"
    return raw.lower()


def verify_schema_compatibility(
    target: Engine | Connection,
    *,
    require_all_tables: bool = True,
) -> dict[str, int]:
    """Verify existing database tables, columns, nullability, PKs, and FKs match ORM models.

    Raises SchemaCompatibilityError on any structural incompatibility rather than
    silently skipping broken tables or overwriting existing data.
    """
    from . import models  # noqa: F401 - register all 17 ORM tables
    from .db import Base

    inspector = sa_inspect(target)
    db_tables = set(inspector.get_table_names())
    expected_tables = Base.metadata.tables

    def _null_count(table_name: str, col_name: str) -> int:
        query = text(f'SELECT COUNT(*) FROM "{table_name}" WHERE "{col_name}" IS NULL')
        if isinstance(target, Connection):
            return int(target.execute(query).scalar() or 0)
        with target.connect() as conn:
            return int(conn.execute(query).scalar() or 0)

    issues: list[str] = []
    missing_tables = sorted(set(expected_tables.keys()) - db_tables)
    if missing_tables and require_all_tables:
        issues.append(f"Missing expected tables: {', '.join(missing_tables)}")

    verified_columns = 0
    for table_name, table in expected_tables.items():
        if table_name not in db_tables:
            continue

        actual_cols = {col["name"]: col for col in inspector.get_columns(table_name)}
        for exp_col in table.columns:
            if exp_col.name not in actual_cols:
                issues.append(f"{table_name}.{exp_col.name}: missing column")
                continue

            verified_columns += 1
            act_col = actual_cols[exp_col.name]

            exp_family = _type_family(exp_col.type)
            act_family = _type_family(act_col["type"])
            if exp_family != act_family:
                issues.append(
                    f"{table_name}.{exp_col.name}: incompatible type {act_col['type']} "
                    f"(expected {exp_family}, got {act_family})"
                )

            # Enforce NOT NULL where ORM requires non-null values.
            # Columns added via legacy additive ALTER TABLE ADD COLUMN ... DEFAULT ... may
            # reflect as NULLABLE in SQLite, which is acceptable ONLY when a non-null default
            # is present and zero NULL rows exist.
            if exp_col.nullable is False and act_col.get("nullable") is True:
                has_default = act_col.get("default") is not None
                nulls = _null_count(table_name, exp_col.name)
                if not has_default or nulls > 0:
                    issues.append(
                        f"{table_name}.{exp_col.name}: expected NOT NULL, found NULLABLE "
                        f"(default={act_col.get('default')!r}, null_rows={nulls})"
                    )

        # Primary key verification
        exp_pk = [col.name for col in table.primary_key.columns]
        act_pk = inspector.get_pk_constraint(table_name).get("constrained_columns") or []
        if exp_pk != act_pk:
            issues.append(
                f"{table_name}: primary key mismatch (expected {exp_pk}, got {act_pk})"
            )

        # Foreign key verification
        actual_fks = {
            (
                fk.get("referred_table"),
                tuple(fk.get("constrained_columns") or ()),
                tuple(fk.get("referred_columns") or ()),
            )
            for fk in inspector.get_foreign_keys(table_name)
        }
        for fk_constraint in table.foreign_key_constraints:
            expected_fk = (
                fk_constraint.referred_table.name,
                tuple(fk_constraint.column_keys),
                tuple(el.column.name for el in fk_constraint.elements),
            )
            if expected_fk not in actual_fks:
                issues.append(
                    f"{table_name}: missing foreign key {expected_fk[1]} -> "
                    f"{expected_fk[0]}{expected_fk[2]}"
                )

        # Explicit unique constraint check (or single-column unique index)
        unique_col_sets: set[tuple[str, ...]] = {
            tuple(uc.get("column_names") or ())
            for uc in inspector.get_unique_constraints(table_name)
        }
        for ix in inspector.get_indexes(table_name):
            if ix.get("unique"):
                unique_col_sets.add(tuple(ix.get("column_names") or ()))

        for exp_uc in table.constraints:
            cols = tuple(c.name for c in getattr(exp_uc, "columns", ()))
            if exp_uc.__class__.__name__ == "UniqueConstraint" and cols:
                if cols not in unique_col_sets:
                    issues.append(
                        f"{table_name}: missing unique constraint on {list(cols)}"
                    )
        for exp_col in table.columns:
            if exp_col.unique and (exp_col.name,) not in unique_col_sets:
                issues.append(
                    f"{table_name}.{exp_col.name}: missing unique constraint/index"
                )

    if issues:
        raise SchemaCompatibilityError(
            "Schema compatibility check failed:\n- " + "\n- ".join(issues)
        )

    return {"tables": len(expected_tables), "columns": verified_columns}


def safe_stamp_baseline(engine: Engine, alembic_cfg, revision: str = "0001_initial_schema") -> None:
    """Verify full schema compatibility before stamping an existing database with Alembic."""
    from alembic import command

    with engine.connect() as conn:
        verify_schema_compatibility(conn, require_all_tables=True)
    command.stamp(alembic_cfg, revision)
