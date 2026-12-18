"""End-to-end LangGraph workflow, HITL approval, SSE streaming, restart, and API tests."""

from io import BytesIO
import json
from pathlib import Path
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.config import Settings, get_settings
from app.db import create_db_engine, get_db, init_db
from app.main import create_app
from app.services.ai_client import AIClientError
from tests.test_extractors import build_valid_pdf_bytes


def _build_app_and_client(tmp_path: Path, *, nvidia_api_key: str = ""):
    db_file = tmp_path / "phase3_test.db"
    cp_file = tmp_path / "phase3_checkpoints.db"
    upload_dir = tmp_path / "uploads"

    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(target_engine=engine)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    test_settings = Settings(
        database_url=f"sqlite:///{db_file.as_posix()}",
        cors_origins=["http://localhost:5173"],
        upload_dir=str(upload_dir),
        langgraph_checkpoint_db=str(cp_file),
        sse_poll_interval_seconds=0.05,
        sse_heartbeat_seconds=0.2,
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
    return TestClient(app), engine, TestingSessionLocal


def _seed_session_with_docs(client: TestClient, headers: dict):
    s_res = client.post(
        "/api/sessions",
        headers=headers,
        json={
            "subject": "Data Structures",
            "topicPrompt": "Trees, Graphs, Sorting",
            "selectedOutputs": ["cited_report", "topic_heatmap", "predicted_questions"],
        },
    )
    assert s_res.status_code == 201
    sid = s_res.json()["id"]

    syl_pdf = build_valid_pdf_bytes(
        [
            "Unit 1: Trees, AVL rotations\nUnit 2: Graphs, BFS and DFS\nUnit 3: Hashing",
        ]
    )
    p22_pdf = build_valid_pdf_bytes(
        [
            "Q3. Explain AVL rotations with a suitable example (8 marks).",
        ]
    )
    p_unknown_pdf = build_valid_pdf_bytes(
        [
            "Q5. Compare BFS and DFS traversals with complexity (10 marks).",
        ]
    )

    up_res = client.post(
        f"/api/sessions/{sid}/upload",
        headers=headers,
        files=[
            ("files", ("Syllabus_DS.pdf", syl_pdf, "application/pdf")),
            ("files", ("Paper_2022.pdf", p22_pdf, "application/pdf")),
            ("files", ("paper_unknown.pdf", p_unknown_pdf, "application/pdf")),
        ],
    )
    assert up_res.status_code == 201
    return sid, up_res.json()["uploaded"]


def test_full_research_workflow_restart_resume_sse_report_and_followup(tmp_path):
    headers = {"X-Device-Id": "device-phase3"}
    client1, engine1, _ = _build_app_and_client(tmp_path)

    with client1:
        sid, docs = _seed_session_with_docs(client1, headers)
        unknown_doc = docs[2]
        assert unknown_doc["paper_year"] is None

        # 1. Start research run (pauses at human approval interrupt)
        run_res = client1.post(
            f"/api/sessions/{sid}/runs",
            headers=headers,
            json={"idempotencyKey": "run-key-1"},
        )
        assert run_res.status_code == 201
        run_data = run_res.json()
        run_id = run_data["id"]
        assert run_data["status"] == "awaiting_approval"
        assert len(run_data["plan"]) >= 4
        assert run_data["approvalRequest"]["status"] == "pending"
        assert run_data["askUser"] is not None

        # Duplicate request with same idempotencyKey returns same run without duplicating
        dup_res = client1.post(
            f"/api/sessions/{sid}/runs",
            headers=headers,
            json={"idempotencyKey": "run-key-1"},
        )
        assert dup_res.json()["id"] == run_id

        # 2. Edit plan before approval
        edited_plan = run_data["plan"][:]
        edited_plan[0]["title"] = "Custom Step: Trees & AVL priority"
        edit_res = client1.put(
            f"/api/runs/{run_id}/plan",
            headers=headers,
            json={"plan": edited_plan},
        )
        assert edit_res.status_code == 200
        assert edit_res.json()["plan"][0]["title"] == "Custom Step: Trees & AVL priority"

        # 3. Answer askUser missing paper year
        ans_res = client1.post(
            f"/api/runs/{run_id}/answer",
            headers=headers,
            json={"answer": "2023", "documentId": unknown_doc["id"]},
        )
        assert ans_res.status_code == 200
        assert ans_res.json()["askUser"]["answeredValue"] == "2023"

        # Cross-device access blocked (403)
        assert (
            client1.get(f"/api/runs/{run_id}", headers={"X-Device-Id": "intruder"}).status_code
            == 403
        )
        assert (
            client1.post(
                f"/api/runs/{run_id}/approve",
                headers={"X-Device-Id": "intruder"},
                json={"decision": "approve"},
            ).status_code
            == 403
        )

    engine1.dispose()

    # 4. Simulate server restart with a brand-new FastAPI app + engine pointing at same SQLite + checkpoint DB
    client2, engine2, _ = _build_app_and_client(tmp_path)
    with client2:
        # Verify persisted awaiting_approval state survived restart
        state_res = client2.get(f"/api/runs/{run_id}", headers=headers)
        assert state_res.status_code == 200
        assert state_res.json()["status"] == "awaiting_approval"

        # Resume workflow from LangGraph SqliteSaver checkpoint
        approve_res = client2.post(
            f"/api/runs/{run_id}/approve",
            headers=headers,
            json={"decision": "approve", "editedPlan": edited_plan, "wait": True},
        )
        assert approve_res.status_code == 200
        approved_data = approve_res.json()
        assert approved_data["status"] == "completed"
        assert approved_data["report_id"] is not None

        # 5. Stream SSE events and test reconnection deduplication via after_seq
        sse_full = client2.get(f"/api/runs/{run_id}/events", headers=headers)
        assert sse_full.status_code == 200
        assert "text/event-stream" in sse_full.headers["content-type"]
        raw_lines = [ln for ln in sse_full.text.splitlines() if ln.startswith("data: ")]
        events_parsed = [json.loads(ln[6:]) for ln in raw_lines]
        event_types = [e["event_type"] for e in events_parsed]
        assert "research_started" in event_types
        assert "plan_generated" in event_types
        assert "plan_approved" in event_types
        assert "document_retrieved" in event_types
        assert "verification_completed" in event_types
        assert "report_generated" in event_types

        # Reconnect after last sequence -> zero duplicates
        last_seq = events_parsed[-1]["seq"]
        sse_reconn = client2.get(
            f"/api/runs/{run_id}/events?after_seq={last_seq}", headers=headers
        )
        reconn_lines = [ln for ln in sse_reconn.text.splitlines() if ln.startswith("data: ")]
        assert reconn_lines == []

        # 6. Fetch verified report
        rep_res = client2.get(f"/api/runs/{run_id}/report", headers=headers)
        assert rep_res.status_code == 200
        report = rep_res.json()
        assert report["subject"] == "Data Structures"
        assert report["stats"]["papersAnalysed"] == 2
        assert len(report["heatmap"]) >= 2
        assert len(report["predictedQuestions"]) >= 1
        assert report["predictedQuestions"][0]["isEstimate"] is True
        assert len(report["citations"]) >= 1
        assert len(report["sourcesCatalog"]) >= 1

        # 7. Grounded follow-up Q&A + insufficient-evidence handling
        fu_ok = client2.post(
            f"/api/sessions/{sid}/followup",
            headers=headers,
            json={"question": "How many marks was AVL rotations?", "runId": run_id},
        )
        assert fu_ok.status_code == 200
        assert fu_ok.json()["sufficient_evidence"] is True
        assert len(fu_ok.json()["citations"]) >= 1

        fu_none = client2.post(
            f"/api/sessions/{sid}/followup",
            headers=headers,
            json={"question": "What is the recipe for chocolate cake?", "runId": run_id},
        )
        assert fu_none.status_code == 200
        assert fu_none.json()["sufficient_evidence"] is False
        assert "do not contain enough evidence" in fu_none.json()["answer"]

    engine2.dispose()


def test_rejection_cancellation_and_mocked_ai_resilience(tmp_path, monkeypatch):
    headers = {"X-Device-Id": "device-ctrl"}
    # Configure dummy key so AI code paths execute, and mock ask_ai_json to fail with timeout/malformed JSON
    client, engine, _ = _build_app_and_client(tmp_path, nvidia_api_key="nvapi-mocked-key")

    monkeypatch.setattr(
        "app.services.research.planner.ask_ai_json",
        lambda *_a, **_kw: (_ for _ in ()).throw(AIClientError("timeout", "Request timed out.")),
    )
    monkeypatch.setattr(
        "app.services.research.doc_researcher.ask_ai_json",
        lambda *_a, **_kw: (_ for _ in ()).throw(AIClientError("malformed_json", "Bad JSON.")),
    )
    monkeypatch.setattr(
        "app.services.research.predictor.ask_ai_json",
        lambda *_a, **_kw: (_ for _ in ()).throw(AIClientError("rate_limited", "Rate limit.")),
    )

    with client:
        sid, _ = _seed_session_with_docs(client, headers)

        # Test rejection flow
        r1 = client.post(f"/api/sessions/{sid}/runs", headers=headers, json={"goal": "Reject test"})
        r1_id = r1.json()["id"]
        rej = client.post(
            f"/api/runs/{r1_id}/approve",
            headers=headers,
            json={"decision": "reject", "reason": "Need more papers first"},
        )
        assert rej.status_code == 200
        assert rej.json()["status"] == "rejected"

        # Test stop/cancel flow
        r2 = client.post(f"/api/sessions/{sid}/runs", headers=headers, json={"goal": "Stop test"})
        r2_id = r2.json()["id"]
        stop = client.post(f"/api/runs/{r2_id}/stop", headers=headers)
        assert stop.status_code == 200
        assert stop.json()["status"] == "stopped"

        # Test fallback completion even when AI raises timeout/malformed JSON/rate_limited
        r3 = client.post(f"/api/sessions/{sid}/runs", headers=headers, json={"goal": "Resilience test"})
        r3_id = r3.json()["id"]
        done = client.post(
            f"/api/runs/{r3_id}/approve",
            headers=headers,
            json={"decision": "approve", "wait": True},
        )
        assert done.status_code == 200
        assert done.json()["status"] == "completed"
        assert done.json()["report_id"] is not None

    engine.dispose()
