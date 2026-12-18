"""SQLite initialization, schema, and relationship tests."""

from datetime import date, datetime, timezone
from sqlalchemy import inspect
from sqlalchemy.orm import sessionmaker

from app.db import Base, create_db_engine, init_db
from app.models import (
    AuditLog,
    Document,
    DocumentChunk,
    LearningProgress,
    QuizAttempt,
    ResearchQuestion,
    ResearchReport,
    ResearchRun,
    SourceCitation,
    StudyPlan,
    StudySession,
    StudyTask,
    VivaAnswer,
    VivaSession,
)

EXPECTED_TABLES = {
    "sessions",
    "documents",
    "document_chunks",
    "research_questions",
    "research_runs",
    "research_reports",
    "source_citations",
    "audit_logs",
    "study_plans",
    "study_tasks",
    "quiz_attempts",
    "learning_progress",
    "viva_sessions",
    "viva_answers",
}


def test_sqlite_initializes_all_tables(tmp_path):
    db_file = tmp_path / "test_aceos.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(target_engine=engine)

    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert EXPECTED_TABLES.issubset(tables)
    engine.dispose()


def test_database_relationships_and_cascades(tmp_path):
    db_file = tmp_path / "test_rel.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(target_engine=engine)
    SessionMaker = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    with SessionMaker() as db:
        sess = StudySession(
            device_id="dev-uuid-123",
            subject="Data Structures",
            exam_date="2026-12-30",
            days_to_exam=12,
            study_hours_per_day=4.0,
            selected_outputs=["cited_report", "study_plan"],
        )
        db.add(sess)
        db.flush()

        doc = Document(
            session_id=sess.id,
            kind="paper",
            title="Paper_2022.pdf",
            storage_ref="uploads/Paper_2022.pdf",
            page_count=6,
            paper_year=2022,
        )
        db.add(doc)
        db.flush()

        chunk = DocumentChunk(
            document_id=doc.id,
            chunk_code="P2022-p3-c2",
            page_number=3,
            question_number="Q3",
            marks=8,
            content="Q3. Explain AVL rotations with a suitable example.",
        )
        db.add(chunk)
        db.flush()

        run = ResearchRun(
            session_id=sess.id,
            goal="What will be asked in Data Structures?",
            status="completed",
            current_step=6,
            total_steps=6,
        )
        db.add(run)
        db.flush()

        question = ResearchQuestion(
            session_id=sess.id,
            run_id=run.id,
            title="Trees: how often?",
            status="Done",
            sort_order=1,
        )
        db.add(question)

        report = ResearchReport(
            session_id=sess.id,
            run_id=run.id,
            subject="Data Structures",
            stats_json={"papersAnalysed": 5},
        )
        db.add(report)
        db.flush()

        citation = SourceCitation(
            report_id=report.id,
            document_id=doc.id,
            chunk_id=chunk.id,
            claim_id="pq-1",
            claim_title="Explain AVL rotations with an example.",
            snippet="Q3. Explain AVL rotations with a suitable example.",
            location_label="Page 3, Question 3",
        )
        db.add(citation)

        audit = AuditLog(
            session_id=sess.id,
            run_id=run.id,
            event_type="approval",
            detail="Approved URL fetch",
            actor="user",
        )
        db.add(audit)

        plan = StudyPlan(
            session_id=sess.id,
            days_to_exam=12,
            readiness_score=62,
        )
        db.add(plan)
        db.flush()

        task = StudyTask(
            study_plan_id=plan.id,
            day_label="Fri, Dec 18",
            day_goal="Trees first",
            is_today=True,
            topic="Trees: AVL rotations",
            hours=1.5,
            done=True,
        )
        db.add(task)

        quiz = QuizAttempt(
            session_id=sess.id,
            concept="AVL rotations",
            question="Which rotation runs?",
            selected_answer="Left rotation",
            is_correct=True,
            confidence_pct=90,
        )
        db.add(quiz)

        prog = LearningProgress(
            session_id=sess.id,
            topic="Trees",
            mastery_score=74,
            forgotten_count=4,
            last_missed_at=datetime.now(timezone.utc),
            study_minutes=90,
            recorded_date=date(2026, 12, 18),
            confidence_pct=78,
            actual_score_pct=74,
        )
        db.add(prog)

        viva = VivaSession(
            session_id=sess.id,
            status="active",
            current_index=2,
            total_questions=5,
        )
        db.add(viva)
        db.flush()

        viva_ans = VivaAnswer(
            viva_session_id=viva.id,
            question_index=0,
            topic="Trees",
            citation_label="P2021 Q1",
            question_text="Worst-case height?",
            transcript="O(log n) for AVL",
            confidence_pct=75,
            score=8,
            error_type="Incomplete reasoning",
        )
        db.add(viva_ans)
        db.commit()

        # Verify relationships resolve cleanly
        loaded = db.get(StudySession, sess.id)
        assert loaded is not None
        assert len(loaded.documents) == 1
        assert loaded.documents[0].chunks[0].chunk_code == "P2022-p3-c2"
        assert loaded.runs[0].questions[0].title == "Trees: how often?"
        assert loaded.reports[0].citations[0].claim_id == "pq-1"
        assert loaded.study_plans[0].tasks[0].done is True
        assert loaded.viva_sessions[0].answers[0].score == 8
        assert len(loaded.audit_logs) == 1
        assert len(loaded.quiz_attempts) == 1
        assert len(loaded.learning_progress) == 1

        # Verify cascade delete cleans up dependent rows
        db.delete(loaded)
        db.commit()
        assert db.query(Document).count() == 0
        assert db.query(DocumentChunk).count() == 0
        assert db.query(StudyTask).count() == 0
        assert db.query(VivaAnswer).count() == 0

    engine.dispose()
