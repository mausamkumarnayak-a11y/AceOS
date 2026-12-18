"""Tests for retrieval, citation verification, syllabus mapping, patterns, and predictions."""

from pathlib import Path
from sqlalchemy.orm import sessionmaker

from app.config import Settings
from app.db import create_db_engine, init_db
from app.models import Document, DocumentChunk, StudySession
from app.services.retrieval import (
    KeywordRetriever,
    RetrievalFilters,
    verify_citation_against_db,
)
from app.services.research.pattern_analyzer import run_pattern_analyzer_agent
from app.services.research.predictor import compute_prediction_confidence
from app.services.research.syllabus_analyzer import run_syllabus_analyzer_agent
from app.services.research.verifier import run_verifier_agent


def _setup_session_db(tmp_path: Path):
    db_file = tmp_path / "retrieval.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(target_engine=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    settings = Settings(
        database_url=f"sqlite:///{db_file.as_posix()}",
        cors_origins=["http://localhost:5173"],
        upload_dir=str(tmp_path / "uploads"),
        langgraph_checkpoint_db=str(tmp_path / "cp.db"),
    )
    return engine, SessionLocal, settings


def test_keyword_retrieval_and_metadata_filtering(tmp_path):
    engine, SessionLocal, _settings = _setup_session_db(tmp_path)
    with SessionLocal() as db:
        sess = StudySession(device_id="dev-ret", subject="Data Structures")
        db.add(sess)
        db.flush()

        d_syl = Document(session_id=sess.id, kind="syllabus", title="Syllabus.pdf", page_count=2)
        d_p22 = Document(
            session_id=sess.id, kind="paper", title="Paper_2022.pdf", page_count=3, paper_year=2022
        )
        d_p23 = Document(
            session_id=sess.id, kind="paper", title="Paper_2023.pdf", page_count=3, paper_year=2023
        )
        db.add_all([d_syl, d_p22, d_p23])
        db.flush()

        c1 = DocumentChunk(
            document_id=d_syl.id,
            chunk_code="SYL-p1-c1",
            page_number=1,
            chunk_order=1,
            content="Unit 1: Trees, AVL rotations",
        )
        c2 = DocumentChunk(
            document_id=d_p22.id,
            chunk_code="P2022-p3-c1",
            page_number=3,
            question_number="Q3",
            marks=8,
            chunk_order=1,
            content="Q3. Explain AVL rotations with a suitable example (8 marks).",
        )
        c3 = DocumentChunk(
            document_id=d_p23.id,
            chunk_code="P2023-p2-c1",
            page_number=2,
            question_number="Q2",
            marks=10,
            chunk_order=1,
            content="Q2. Compare BFS and DFS graph traversals (10 marks).",
        )
        db.add_all([c1, c2, c3])
        db.commit()

        retriever = KeywordRetriever()
        # Filter by paper_year
        hits_2022 = retriever.retrieve(
            db,
            "AVL rotations",
            RetrievalFilters(session_id=sess.id, paper_year=2022),
        )
        assert len(hits_2022) == 1
        assert hits_2022[0].chunk_id == c2.id
        assert hits_2022[0].page_number == 3
        assert hits_2022[0].question_number == "Q3"

        # Filter by kind='syllabus'
        hits_syl = retriever.retrieve(
            db,
            "AVL rotations",
            RetrievalFilters(session_id=sess.id, kinds=["syllabus"]),
        )
        assert len(hits_syl) == 1
        assert hits_syl[0].chunk_id == c1.id

        # Citation verification accepts genuine match and rejects fabricated chunk or wrong text
        ok_ev = verify_citation_against_db(db, sess.id, c2.id, "Explain AVL rotations")
        assert ok_ev is not None
        assert ok_ev.page_number == 3

        assert verify_citation_against_db(db, sess.id, "non-existent-chunk") is None
        assert (
            verify_citation_against_db(
                db, sess.id, c2.id, "Completely fabricated claim about quantum physics"
            )
            is None
        )
    engine.dispose()


def test_syllabus_pattern_prediction_and_verifier_conflicts(tmp_path):
    engine, SessionLocal, settings = _setup_session_db(tmp_path)
    with SessionLocal() as db:
        sess = StudySession(device_id="dev-pat", subject="Data Structures")
        db.add(sess)
        db.flush()

        from app.models import ResearchRun

        run = ResearchRun(session_id=sess.id, goal="Test pattern", status="running")
        db.add(run)
        db.flush()

        d_syl = Document(session_id=sess.id, kind="syllabus", title="Syllabus.pdf", page_count=1)
        d_p22 = Document(
            session_id=sess.id, kind="paper", title="Paper_2022.pdf", page_count=1, paper_year=2022
        )
        d_p23 = Document(
            session_id=sess.id, kind="paper", title="Paper_2023.pdf", page_count=1, paper_year=2023
        )
        db.add_all([d_syl, d_p22, d_p23])
        db.flush()

        c_syl = DocumentChunk(
            document_id=d_syl.id,
            chunk_code="SYL-p1-c1",
            page_number=1,
            chunk_order=1,
            content="Unit 1: Trees, AVL rotations\nUnit 2: Hashing, Collision chaining",
        )
        c_p22 = DocumentChunk(
            document_id=d_p22.id,
            chunk_code="P2022-p1-c1",
            page_number=1,
            question_number="Q3",
            marks=8,
            chunk_order=1,
            content="Q3. Explain AVL rotations with example (8 marks).",
        )
        c_p23 = DocumentChunk(
            document_id=d_p23.id,
            chunk_code="P2023-p1-c1",
            page_number=1,
            question_number="Q4",
            marks=10,
            chunk_order=1,
            content="Q4. Trace AVL tree insertions and Heapify algorithm (10 marks).",
        )
        db.add_all([c_syl, c_p22, c_p23])
        db.commit()

        state = {
            "run_id": run.id,
            "session_id": sess.id,
            "subject": "Data Structures",
            "topic_prompt": "",
            "plan": [
                {"id": "s1", "title": "Step 1", "status": "Done"},
                {"id": "s2", "title": "Step 2", "status": "Pending"},
                {"id": "s3", "title": "Step 3", "status": "Pending"},
            ],
            "document_findings": {
                "concepts": [
                    {"topic": "Trees", "summary": "AVL rotations keep trees balanced.", "chunk_ids": [c_p22.id]},
                    {"topic": "Unsupported claim", "summary": "No real chunk.", "chunk_ids": ["fake-id"]},
                ],
                "ai_used": False,
            },
            "predictions": [
                {
                    "id": "p1",
                    "question": "Explain AVL rotations with example.",
                    "topic": "Trees",
                    "confidence_score": 88,
                    "confidence": "High",
                    "is_estimate": True,
                    "citation_label": "P2022 Q3",
                    "chunk_ids": [c_p22.id],
                },
                {
                    "id": "p_bad",
                    "question": "Fabricated prediction",
                    "topic": "Phantom",
                    "confidence_score": 90,
                    "confidence": "High",
                    "is_estimate": True,
                    "citation_label": "P9999 Q9",
                    "chunk_ids": ["nonexistent"],
                },
            ],
        }

        syl_res = run_syllabus_analyzer_agent(state, db, settings)
        state.update(syl_res)
        assert "Hashing" in state["syllabus_analysis"]["insufficient_coverage_topics"]

        pat_res = run_pattern_analyzer_agent(state, db, settings)
        state.update(pat_res)
        assert state["pattern_analysis"]["papers_analysed"] == 2
        assert state["pattern_analysis"]["insufficient_historical_data"] is False
        trees_topic = next(t for t in state["pattern_analysis"]["topics"] if t["topic"] == "Trees")
        assert trees_topic["papers_count"] == 2
        assert trees_topic["years"] == [2022, 2023]
        assert trees_topic["total_marks"] == 18

        ver_res = run_verifier_agent(state, db, settings)
        # Unsupported claim and fabricated prediction removed from verified outputs
        assert len(ver_res["verified_claims"]) == 1
        assert len(ver_res["predictions"]) == 1
        assert len(ver_res["conflicts"]) >= 1
        assert any("open questions" in oq["text"].lower() or "could not verify" in oq["text"].lower() for oq in ver_res["open_questions"])
    engine.dispose()


def test_insufficient_historical_data_and_prediction_confidence(tmp_path):
    engine, SessionLocal, settings = _setup_session_db(tmp_path)
    with SessionLocal() as db:
        sess = StudySession(device_id="dev-insuff", subject="Physics")
        db.add(sess)
        db.flush()
        from app.models import ResearchRun

        run = ResearchRun(session_id=sess.id, goal="Test single paper", status="running")
        db.add(run)
        db.flush()
        doc = Document(session_id=sess.id, kind="paper", title="Paper_2024.pdf", page_count=1, paper_year=2024)
        db.add(doc)
        db.flush()
        db.add(
            DocumentChunk(
                document_id=doc.id,
                chunk_code="P2024-p1-c1",
                page_number=1,
                question_number="Q1",
                marks=5,
                chunk_order=1,
                content="Q1. State Gauss law (5 marks).",
            )
        )
        db.commit()

        res = run_pattern_analyzer_agent(
            {"run_id": run.id, "session_id": sess.id, "plan": []}, db, settings
        )
        assert res["pattern_analysis"]["insufficient_historical_data"] is True
        assert "cannot be established" in res["pattern_analysis"]["trend_note"]

    score, label, reason = compute_prediction_confidence(
        papers_count=3, total_papers=4, years=[2022, 2023, 2024], total_marks=24, syllabus_covered=True
    )
    assert score >= 75
    assert label == "High"
    assert "3 of 4 paper(s)" in reason
    engine.dispose()
