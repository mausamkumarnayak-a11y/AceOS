"""Tests for the History feature: listing a device's past sessions and deleting one."""

from tests.test_research_workflow_api import _build_app_and_client, _seed_session_with_docs


def test_list_sessions_skips_empty_and_is_scoped_to_device(tmp_path):
    client, engine, _ = _build_app_and_client(tmp_path)
    mine = {"X-Device-Id": "device-history-a"}
    other = {"X-Device-Id": "device-history-b"}

    with client:
        # Empty session (nothing added) must not clutter the History page.
        empty = client.post("/api/sessions", headers=mine, json={"subject": "Blank"})
        assert empty.status_code == 201

        # Session that only has a typed topic is kept.
        topic = client.post(
            "/api/sessions",
            headers=mine,
            json={"subject": "Topic only", "topicPrompt": "Explain AVL trees"},
        )
        assert topic.status_code == 201

        # Session with uploaded sources is kept and reports its source count.
        sid, docs = _seed_session_with_docs(client, mine)

        # Another device has its own session which must never leak.
        client.post(
            "/api/sessions",
            headers=other,
            json={"subject": "Not mine", "topicPrompt": "secret"},
        )

        listed = client.get("/api/sessions", headers=mine)
        assert listed.status_code == 200
        rows = listed.json()["sessions"]
        subjects = {r["subject"] for r in rows}
        assert subjects == {"Topic only", "Data Structures"}

        ds_row = next(r for r in rows if r["id"] == sid)
        assert ds_row["source_count"] == len(docs) == 3
        assert ds_row["latest_run_id"] is None
        assert ds_row["has_report"] is False

        # Header is required.
        assert client.get("/api/sessions").status_code == 400
    engine.dispose()


def test_history_shows_finished_run_and_delete_removes_everything(tmp_path):
    client, engine, SessionLocal = _build_app_and_client(tmp_path)
    headers = {"X-Device-Id": "device-history-run"}
    intruder = {"X-Device-Id": "device-history-intruder"}

    with client:
        sid, docs = _seed_session_with_docs(client, headers)
        run = client.post(f"/api/sessions/{sid}/runs", headers=headers, json={})
        assert run.status_code == 201
        run_id = run.json()["id"]
        approved = client.post(
            f"/api/runs/{run_id}/approve",
            headers=headers,
            json={"decision": "approve", "wait": True},
        )
        assert approved.status_code == 200
        assert approved.json()["status"] == "completed"

        row = client.get("/api/sessions", headers=headers).json()["sessions"][0]
        assert row["id"] == sid
        assert row["latest_run_id"] == run_id
        assert row["latest_run_status"] == "completed"
        assert row["has_report"] is True

        # Someone else cannot delete it.
        assert client.delete(f"/api/sessions/{sid}", headers=intruder).status_code == 403

        # Stored files exist before deletion.
        upload_root = tmp_path / "uploads"
        assert any(p.is_file() for p in upload_root.rglob("*"))

        # Owner deletes the whole session (sources, run, report, citations cascade).
        assert client.delete(f"/api/sessions/{sid}", headers=headers).status_code == 204
        assert client.get(f"/api/sessions/{sid}", headers=headers).status_code == 404
        assert client.get(f"/api/runs/{run_id}", headers=headers).status_code == 404
        assert client.get("/api/sessions", headers=headers).json()["sessions"] == []

        # Uploaded files were removed from disk too.
        assert not any(p.is_file() for p in upload_root.rglob("*"))
    engine.dispose()
