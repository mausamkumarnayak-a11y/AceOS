"""Tests for Phase 4 Learn, Flashcards, Quizzes, Short Notes, Study Plan, Viva, and Progress."""

from pathlib import Path
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.config import Settings, get_settings
from app.db import create_db_engine, get_db, init_db
from app.main import create_app
from app.services.ai_client import AIClientError
from tests.test_extractors import build_valid_pdf_bytes


def _build_client(tmp_path: Path, *, nvidia_api_key: str = ""):
    db_file = tmp_path / "phase4.db"
    cp_file = tmp_path / "phase4_cp.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(target_engine=engine)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    test_settings = Settings(
        database_url=f"sqlite:///{db_file.as_posix()}",
        cors_origins=["http://localhost:5173"],
        upload_dir=str(tmp_path / "uploads"),
        langgraph_checkpoint_db=str(cp_file),
        sse_poll_interval_seconds=0.05,
        nvidia_api_key=nvidia_api_key,
    )

    app = create_app()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    return TestClient(app), engine


def _seed_session_and_report(client: TestClient, headers: dict):
    s = client.post(
        "/api/sessions",
        headers=headers,
        json={
            "subject": "Data Structures",
            "daysToExam": 6,
            "studyHoursPerDay": 3.0,
            "topicPrompt": "AVL trees, Graphs BFS DFS",
            "selectedOutputs": ["cited_report", "study_plan", "flashcards", "quiz", "short_notes", "voice_viva"],
        },
    )
    assert s.status_code == 201
    sid = s.json()["id"]

    syl = build_valid_pdf_bytes(["Unit 1: Trees, AVL rotations\nUnit 2: Graphs, BFS and DFS"])
    p22 = build_valid_pdf_bytes(["Q3. Explain AVL rotations with balance factor O(log n) (8 marks)."])
    p23 = build_valid_pdf_bytes(["Q5. Compare BFS queue and DFS stack complexity O(V + E) (10 marks)."])

    up = client.post(
        f"/api/sessions/{sid}/upload",
        headers=headers,
        files=[
            ("files", ("Syllabus_DS.pdf", syl, "application/pdf")),
            ("files", ("Paper_2022.pdf", p22, "application/pdf")),
            ("files", ("Paper_2023.pdf", p23, "application/pdf")),
        ],
    )
    assert up.status_code == 201

    run = client.post(f"/api/sessions/{sid}/runs", headers=headers, json={})
    rid = run.json()["id"]
    app_res = client.post(
        f"/api/runs/{rid}/approve",
        headers=headers,
        json={"decision": "approve", "wait": True},
    )
    assert app_res.json()["status"] == "completed"
    return sid, rid


def test_learn_flashcards_quizzes_and_notes_with_mocked_and_fallback_ai(tmp_path, monkeypatch):
    headers = {"X-Device-Id": "dev-p4-learn"}
    client, engine = _build_client(tmp_path, nvidia_api_key="nvapi-mock")

    # Mock AI returning timeout for explain_concept to confirm fallback works cleanly
    monkeypatch.setattr(
        "app.services.learning_service.ask_ai_json",
        lambda *_a, **_kw: (_ for _ in ()).throw(AIClientError("timeout", "Timed out.")),
    )

    with client:
        sid, _rid = _seed_session_and_report(client, headers)

        # Fresh progress shows insufficient data honestly (no fabricated records)
        empty_prog = client.get(f"/api/progress/{sid}", headers=headers)
        assert empty_prog.status_code == 200
        assert empty_prog.json()["has_sufficient_data"] is False
        assert empty_prog.json()["mistakes"]["total"] == 0

        # Explain concept across modes
        for mode in ("simple", "detailed", "exam", "real_world"):
            exp = client.post(
                "/api/learn/explain",
                headers=headers,
                json={"sessionId": sid, "concept": "AVL rotations", "mode": mode, "level": "intermediate"},
            )
            assert exp.status_code == 200
            body = exp.json()
            assert body["title"] == "AVL rotations"
            assert body["realWorldExample"] is None  # no fake example when AI is unavailable
            assert body["sourceMode"] == "files"
            assert len(body["citations"]) >= 1

        # Check yourself: wrong with high confidence -> Overconfidence
        chk_wrong = client.post(
            "/api/learn/check",
            headers=headers,
            json={
                "sessionId": sid,
                "concept": "AVL rotations",
                "question": "Which rotation fixes 10, 20, 30?",
                "selectedAnswer": "Right rotation",
                "correctAnswer": "Left rotation",
                "confidencePct": 90,
            },
        )
        assert chk_wrong.status_code == 200
        assert chk_wrong.json()["is_correct"] is False
        assert chk_wrong.json()["errorType"] == "Overconfidence"
        assert chk_wrong.json()["forgottenCount"] == 1

        # Check yourself: correct answer
        chk_right = client.post(
            "/api/learn/check",
            headers=headers,
            json={
                "sessionId": sid,
                "concept": "BFS and DFS",
                "question": "Which traversal uses a queue?",
                "selectedAnswer": "BFS",
                "correctAnswer": "BFS",
                "confidencePct": 85,
            },
        )
        assert chk_right.status_code == 200
        assert chk_right.json()["is_correct"] is True
        assert chk_right.json()["errorType"] is None

        # Flashcards generate, list, and status update
        fc_gen = client.post(
            f"/api/sessions/{sid}/flashcards/generate",
            headers=headers,
            json={"topic": "AVL", "count": 3},
        )
        assert fc_gen.status_code == 201
        cards = fc_gen.json()
        assert len(cards) >= 1
        assert cards[0]["source_chunk_id"] is not None

        fc_upd = client.patch(
            f"/api/flashcards/{cards[0]['id']}",
            headers=headers,
            json={"status": "known"},
        )
        assert fc_upd.status_code == 200
        assert fc_upd.json()["status"] == "known"
        assert fc_upd.json()["review_count"] == 1

        # Quizzes generate (both mcq & short_answer)
        qz = client.post(
            f"/api/sessions/{sid}/quizzes/generate",
            headers=headers,
            json={"count": 2},
        )
        assert qz.status_code == 200
        assert len(qz.json()) == 2
        formats = {q["format"] for q in qz.json()}
        assert "mcq" in formats

        # Short notes generate & list
        notes_res = client.post(
            f"/api/sessions/{sid}/notes/generate",
            headers=headers,
            json={},
        )
        assert notes_res.status_code == 201
        assert len(notes_res.json()) >= 1
        assert len(notes_res.json()[0]["citations"]) >= 1

        listed_notes = client.get(f"/api/sessions/{sid}/notes", headers=headers)
        assert listed_notes.status_code == 200
        assert len(listed_notes.json()) == len(notes_res.json())

        # Cross-device protection
        assert (
            client.get(f"/api/sessions/{sid}/flashcards", headers={"X-Device-Id": "other"}).status_code
            == 403
        )
    engine.dispose()


def test_study_plan_viva_and_progress_integration(tmp_path):
    headers = {"X-Device-Id": "dev-p4-plan"}
    client, engine = _build_client(tmp_path)

    with client:
        sid, _rid = _seed_session_and_report(client, headers)

        # 1. Fetch generated study plan and verify daily hours never exceed 3.0 h
        plan_res = client.get(f"/api/sessions/{sid}/plan", headers=headers)
        assert plan_res.status_code == 200
        plan = plan_res.json()
        assert plan["daysToExam"] == 6
        assert plan["dailyHours"] == 3.0
        for day in plan["days"]:
            assert day["totalHours"] <= 3.01

        first_task = plan["days"][0]["tasks"][0]

        # 2. Complete a study task
        tick_res = client.patch(
            f"/api/plan/tasks/{first_task['id']}",
            headers=headers,
            json={"done": True},
        )
        assert tick_res.status_code == 200
        assert tick_res.json()["done"] is True

        # Attempting to exceed daily_hours cap rejected with 400
        bad_hours = client.patch(
            f"/api/plan/tasks/{first_task['id']}",
            headers=headers,
            json={"hours": 10.0},
        )
        assert bad_hours.status_code == 400

        # Regenerating without approval when tasks are completed returns 409
        unapproved = client.post(
            f"/api/sessions/{sid}/plan",
            headers=headers,
            json={"approved": False},
        )
        assert unapproved.status_code == 409

        # Approved regeneration succeeds
        approved = client.post(
            f"/api/sessions/{sid}/plan",
            headers=headers,
            json={"approved": True, "studyHoursPerDay": 2.5},
        )
        assert approved.status_code == 200
        assert approved.json()["dailyHours"] == 2.5

        # 3. Voice Viva question generation + evaluation + summary
        vq = client.post(
            "/api/viva/question",
            headers=headers,
            json={"sessionId": sid, "difficulty": "medium", "count": 2},
        )
        assert vq.status_code == 200
        viva = vq.json()
        viva_id = viva["viva_session_id"]
        assert len(viva["questions"]) == 2

        eval1 = client.post(
            "/api/viva/evaluate",
            headers=headers,
            json={
                "vivaSessionId": viva_id,
                "questionIndex": 0,
                "answerText": "AVL rotations check balance factor to maintain O(log n) height.",
                "confidencePct": 85,
            },
        )
        assert eval1.status_code == 200
        assert len(eval1.json()["attempts"]) == 1

        eval2 = client.post(
            "/api/viva/evaluate",
            headers=headers,
            json={
                "vivaSessionId": viva_id,
                "questionIndex": 1,
                "answerText": "BFS uses a queue and DFS uses a stack, both O(V + E).",
                "confidencePct": 70,
            },
        )
        assert eval2.status_code == 200
        done_viva = eval2.json()
        assert done_viva["status"] == "completed"
        assert done_viva["summary"] is not None
        assert done_viva["summary"]["totalQuestions"] == 2

        # 4. Progress analytics reflects real viva & quiz activity
        prog_res = client.get(f"/api/progress/{sid}", headers=headers)
        assert prog_res.status_code == 200
        prog = prog_res.json()
        assert prog["has_sufficient_data"] is True
        assert prog["readiness"]["vivaAvgPct"] > 0
        assert len(prog["confidenceVsPerformance"]["topics"]) >= 1
        assert len(prog["recommendations"]) >= 1

        # Cross-device check on viva & progress
        assert (
            client.get(f"/api/viva/{viva_id}", headers={"X-Device-Id": "intruder"}).status_code
            == 403
        )


def test_quiz_difficulty_true_false_and_notes_crud_with_ownership(tmp_path):
    client, engine = _build_client(tmp_path, nvidia_api_key="")
    headers = {"X-Device-Id": "dev-p4-crud"}
    other = {"X-Device-Id": "intruder-dev"}

    try:
        sess_res = client.post(
            "/api/sessions",
            headers=headers,
            json={"subject": "Operating Systems", "topicPrompt": "Deadlocks, Scheduling"},
        )
        assert sess_res.status_code == 201
        sid = sess_res.json()["id"]

        up = client.post(
            f"/api/sessions/{sid}/upload",
            headers=headers,
            files=[
                ("files", ("os_notes.txt", b"Coffman deadlock conditions: mutual exclusion, hold and wait, no preemption, circular wait.", "text/plain")),
                ("files", ("os_sched.txt", b"Round robin scheduling uses a fixed time quantum for fair CPU sharing.", "text/plain")),
                ("files", ("os_paging.txt", b"TLB caches recent virtual-to-physical page table translations.", "text/plain")),
            ],
        )
        assert up.status_code == 201

        # Quiz with difficulty=hard produces mcq, true_false, and short_answer
        qz = client.post(
            f"/api/sessions/{sid}/quizzes/generate",
            headers=headers,
            json={"topic": "Deadlocks", "count": 3, "difficulty": "hard"},
        )
        assert qz.status_code == 200
        q_items = qz.json()
        assert len(q_items) == 3
        formats = {q["format"] for q in q_items}
        assert {"mcq", "true_false", "short_answer"}.issubset(formats)
        assert all(q["difficulty"] == "hard" for q in q_items)
        tf_item = next(q for q in q_items if q["format"] == "true_false")
        assert tf_item["options"] == ["True", "False"]

        # Short notes CRUD: create, list, edit, cross-device reject, delete
        created = client.post(
            f"/api/sessions/{sid}/notes",
            headers=headers,
            json={
                "topic": "Deadlocks",
                "subtopic": "Prevention",
                "title": "Four Coffman Conditions",
                "summary": "Break any one condition to prevent deadlock.",
                "formulas": ["Resources >= Processes"],
            },
        )
        assert created.status_code == 201
        note_id = created.json()["id"]

        assert client.patch(f"/api/notes/{note_id}", headers=other, json={"title": "Hacked"}).status_code == 403
        assert client.delete(f"/api/notes/{note_id}", headers=other).status_code == 403

        edited = client.patch(
            f"/api/notes/{note_id}",
            headers=headers,
            json={"title": "Coffman Deadlock Conditions (Updated)", "summary": "All 4 must hold simultaneously."},
        )
        assert edited.status_code == 200
        assert edited.json()["title"] == "Coffman Deadlock Conditions (Updated)"

        listed = client.get(f"/api/sessions/{sid}/notes", headers=headers)
        assert listed.status_code == 200
        assert any(n["id"] == note_id and n["summary"] == "All 4 must hold simultaneously." for n in listed.json())

        deleted = client.delete(f"/api/notes/{note_id}", headers=headers)
        assert deleted.status_code == 204
        assert all(n["id"] != note_id for n in client.get(f"/api/sessions/{sid}/notes", headers=headers).json())
    finally:
        engine.dispose()


def test_citation_flag_persistence_and_cross_device_protection(tmp_path):
    client, engine = _build_client(tmp_path, nvidia_api_key="")
    headers = {"X-Device-Id": "dev-flag-owner"}
    other = {"X-Device-Id": "dev-flag-intruder"}

    try:
        sess_res = client.post(
            "/api/sessions",
            headers=headers,
            json={"subject": "Algorithms", "topicPrompt": "Dijkstra and Dynamic Programming"},
        )
        assert sess_res.status_code == 201
        sid = sess_res.json()["id"]

        up = client.post(
            f"/api/sessions/{sid}/upload",
            headers=headers,
            files=[
                ("files", ("algo.txt", b"Q1. Dijkstra greedy shortest path requires non-negative edge weights (10 marks).", "text/plain")),
            ],
        )
        assert up.status_code == 201

        run_res = client.post(f"/api/sessions/{sid}/runs", headers=headers, json={"goal": "Analyze Algorithms"})
        assert run_res.status_code == 201
        rid = run_res.json()["id"]

        app_res = client.post(
            f"/api/runs/{rid}/approve",
            headers=headers,
            json={"decision": "approve", "wait": True},
        )
        assert app_res.status_code == 200

        rep_res = client.get(f"/api/runs/{rid}/report", headers=headers)
        assert rep_res.status_code == 200
        rep = rep_res.json()
        assert rep["flaggedClaimIds"] == []
        claim_id = rep["summaryClaims"][0]["id"] if rep["summaryClaims"] else "claim-custom-1"
        src_ids = rep["summaryClaims"][0].get("sourceIds", []) if rep["summaryClaims"] else []

        # Cross-device cannot flag
        assert (
            client.post(
                f"/api/runs/{rid}/citations/flag",
                headers=other,
                json={"claim_id": claim_id, "source_ids": src_ids, "flagged": True},
            ).status_code
            == 403
        )

        # Owner flags claim -> persisted in report & AuditLog
        flag_res = client.post(
            f"/api/runs/{rid}/citations/flag",
            headers=headers,
            json={"claim_id": claim_id, "source_ids": src_ids, "source_title": "algo.txt", "flagged": True},
        )
        assert flag_res.status_code == 200
        assert claim_id in flag_res.json()["flaggedClaimIds"]

        reloaded = client.get(f"/api/runs/{rid}/report", headers=headers).json()
        assert claim_id in reloaded["flaggedClaimIds"]

        run_after = client.get(f"/api/runs/{rid}", headers=headers).json()
        assert any("Flagged source claim" in a["text"] for a in run_after["auditLog"])
    finally:
        engine.dispose()
        assert (
            client.get(f"/api/progress/{sid}", headers={"X-Device-Id": "intruder"}).status_code
            == 403
        )
    engine.dispose()


def test_topic_only_prompt_decoding_generates_report_and_learn_content(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        "app.services.topic_guide._fetch_trusted_topic_reference",
        lambda topic: ("Python is a high-level programming language known for readable syntax.", "https://en.wikipedia.org/wiki/Python_(programming_language)"),
    )
    from app.services.topic_guide import decode_topic_intent

    assert decode_topic_intent("I want to learn python", "Python") == "Python"
    assert decode_topic_intent("teach me dynamic programming", "") == "Dynamic Programming"
    assert decode_topic_intent("about oceans", "Geography") == "Oceans"
    assert decode_topic_intent("Explain about Oceans", "Geography") == "Oceans"

    client, engine = _build_client(tmp_path)
    headers = {"X-Device-Id": "dev-topic-only"}
    try:
        s = client.post(
            "/api/sessions",
            headers=headers,
            json={
                "subject": "Python",
                "daysToExam": 12,
                "studyHoursPerDay": 4.0,
                "topicPrompt": "I want to learn python",
                "selectedOutputs": ["cited_report", "study_plan", "flashcards", "quiz", "short_notes"],
            },
        )
        assert s.status_code == 201
        sid = s.json()["id"]

        run_resp = client.post(f"/api/sessions/{sid}/runs", headers=headers, json={})
        assert run_resp.status_code == 201
        rid = run_resp.json()["id"]

        approve = client.post(
            f"/api/runs/{rid}/approve",
            headers=headers,
            json={"decision": "approve", "wait": True},
        )
        assert approve.status_code == 200

        rep_resp = client.get(f"/api/runs/{rid}/report", headers=headers)
        assert rep_resp.status_code == 200
        report = rep_resp.json()

        assert report["stats"]["papersAnalysed"] == 0
        assert len(report["summaryClaims"]) >= 1
        assert len(report["heatmap"]) >= 1
        assert len(report["predictedQuestions"]) >= 1
        assert report["conflicts"] == []

        explain = client.post(
            "/api/learn/explain",
            headers=headers,
            json={"sessionId": sid, "concept": "Python", "mode": "simple"},
        )
        assert explain.status_code == 200
        body = explain.json()
        assert body["title"]
        assert body["oneLine"]
        assert body["sourceMode"] in {"files", "ai_guide"}
        assert len(body["citations"]) >= 1
    finally:
        engine.dispose()
