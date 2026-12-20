from pathlib import Path

from tests.test_phase4_learning_plan_viva_progress import _build_client
from app.services.retrieval import keyword_variants, keyword_coverage


def _make_session_with_unrelated_docs(client, headers):
    sid = client.post(
        "/api/sessions", headers=headers, json={"subject": "Geography", "topicPrompt": "Oceans"}
    ).json()["id"]
    up = client.post(
        f"/api/sessions/{sid}/upload",
        headers=headers,
        files=[
            ("files", ("Syllabus_DS.txt", b"Unit 1: AVL trees and rotations keep binary search trees balanced.", "text/plain")),
            ("files", ("Paper_2022.txt", b"Q1 (10 marks): Explain linked list insertion and deletion.", "text/plain")),
        ],
    )
    assert up.status_code == 201
    return sid


def test_stemming_matches_plurals():
    assert "ocean" in keyword_variants("oceans")
    assert keyword_coverage("oceans", "The Pacific Ocean is the largest.") == 1.0
    assert keyword_coverage("oceans", "AVL trees rotate.") == 0.0


def test_unrelated_files_are_not_returned_and_guide_is_built_once(tmp_path, monkeypatch):
    client, engine = _build_client(tmp_path, nvidia_api_key="")
    headers = {"X-Device-Id": "dev-gk"}
    calls = {"n": 0}

    def fake_ref(topic):
        calls["n"] += 1
        return (
            "Oceans are large bodies of salt water covering about 71 percent of Earth. "
            "The five oceans are Pacific, Atlantic, Indian, Southern and Arctic.",
            "https://en.wikipedia.org/wiki/Ocean",
        )

    monkeypatch.setattr("app.services.topic_guide._fetch_trusted_topic_reference", fake_ref)
    try:
        with client:
            sid = _make_session_with_unrelated_docs(client, headers)
            for _ in range(2):
                r = client.post(
                    "/api/learn/explain",
                    headers=headers,
                    json={"sessionId": sid, "concept": "Oceans", "mode": "simple", "level": "beginner"},
                )
                assert r.status_code == 200
                body = r.json()
                assert body["sourceMode"] == "ai_guide"
                text = (body["oneLine"] + body["detailedExplanation"]).lower()
                assert "avl" not in text and "linked list" not in text
                assert "ocean" in text
                titles = {c["source_title"] for c in body["citations"]}
                assert titles == {"Study Guide: Oceans"}
            assert calls["n"] == 1  # guide built once, then reused
    finally:
        engine.dispose()


def test_file_topic_still_uses_files(tmp_path, monkeypatch):
    client, engine = _build_client(tmp_path, nvidia_api_key="")
    headers = {"X-Device-Id": "dev-gk2"}
    monkeypatch.setattr(
        "app.services.topic_guide._fetch_trusted_topic_reference", lambda t: (None, None)
    )
    try:
        with client:
            sid = _make_session_with_unrelated_docs(client, headers)
            r = client.post(
                "/api/learn/explain",
                headers=headers,
                json={"sessionId": sid, "concept": "AVL trees", "mode": "simple", "level": "beginner"},
            )
            body = r.json()
            assert body["sourceMode"] == "files"
            assert any("Syllabus_DS" in c["source_title"] for c in body["citations"])
    finally:
        engine.dispose()


def test_no_material_available_says_so_without_fake_citations(tmp_path, monkeypatch):
    client, engine = _build_client(tmp_path, nvidia_api_key="")
    headers = {"X-Device-Id": "dev-gk3"}
    monkeypatch.setattr(
        "app.services.topic_guide._fetch_trusted_topic_reference", lambda t: (None, None)
    )
    try:
        with client:
            sid = _make_session_with_unrelated_docs(client, headers)
            r = client.post(
                "/api/learn/explain",
                headers=headers,
                json={"sessionId": sid, "concept": "Tectonic Plates", "mode": "simple", "level": "beginner"},
            )
            body = r.json()
            assert body["citations"] == []
            assert body["sourceMode"] == "none"
            assert "Couldn't build" in body["oneLine"]
    finally:
        engine.dispose()


def test_quiz_is_not_filler_when_ai_is_down_for_a_guide_topic(tmp_path, monkeypatch):
    client, engine = _build_client(tmp_path, nvidia_api_key="")
    headers = {"X-Device-Id": "dev-gk4"}
    monkeypatch.setattr(
        "app.services.topic_guide._fetch_trusted_topic_reference",
        lambda t: ("Oceans cover about 71 percent of Earth.", "https://en.wikipedia.org/wiki/Ocean"),
    )
    try:
        with client:
            sid = _make_session_with_unrelated_docs(client, headers)
            r = client.post(
                f"/api/sessions/{sid}/quizzes/generate",
                headers=headers,
                json={"topic": "Oceans", "count": 3, "difficulty": "medium"},
            )
            assert r.status_code == 503
    finally:
        engine.dispose()


def test_ai_status_endpoint_reports_failure_reason(tmp_path):
    client, engine = _build_client(tmp_path, nvidia_api_key="")
    try:
        with client:
            body = client.get("/api/ai/status").json()
            assert body["ok"] is False
            assert body["code"] == "missing_credentials"
            assert "nvapi" not in str(body).lower()
    finally:
        engine.dispose()


def test_json_parser_accepts_prose_wrapped_json():
    from app.services.ai_client import _parse_json_object

    assert _parse_json_object('Sure! Here you go: {"a": 1} Hope that helps.') == {"a": 1}
