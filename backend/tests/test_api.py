"""API and CORS tests for AceOS FastAPI backend."""

from fastapi.testclient import TestClient
from app.main import create_app


def test_health_endpoint():
    app = create_app()
    with TestClient(app) as client:
        res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["service"] == "aceos-backend"
    assert body["database"] == "connected"
    assert "ai_configured" in body
    assert isinstance(body["ai_configured"], bool)
    # Never expose API keys or sensitive env fields
    assert "nvidia_api_key" not in body
    assert "api_key" not in body


def test_sample_endpoint_matches_frontend_contract():
    app = create_app()
    with TestClient(app) as client:
        res = client.get("/api/sample")
    assert res.status_code == 200
    data = res.json()

    expected_top_keys = {
        "session",
        "traceRun",
        "sourcesCatalog",
        "report",
        "learnConcepts",
        "studyPlan",
        "viva",
        "progress",
    }
    assert expected_top_keys.issubset(set(data.keys()))

    assert data["session"]["subject"] == "Data Structures"
    assert data["session"]["daysToExam"] == 12
    assert len(data["session"]["sources"]) == 2
    assert data["traceRun"]["goal"] == "What will be asked in Data Structures?"
    assert len(data["traceRun"]["plan"]) == 6
    assert len(data["traceRun"]["events"]) == 5
    assert data["report"]["stats"]["papersAnalysed"] == 5
    assert len(data["report"]["heatmap"]) == 5
    assert len(data["learnConcepts"]) == 2
    assert data["studyPlan"]["totalTasksCount"] == 31
    assert data["viva"]["totalQuestions"] == 5
    assert data["progress"]["readiness"]["overall"] == 62


def test_cors_allows_vite_dev_origin():
    app = create_app()
    with TestClient(app) as client:
        res = client.options(
            "/api/sample",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "GET",
            },
        )
    assert res.status_code == 200
    assert res.headers.get("access-control-allow-origin") == "http://localhost:5173"

    with TestClient(app) as client:
        bad = client.options(
            "/api/sample",
            headers={
                "Origin": "https://evil.example.com",
                "Access-Control-Request-Method": "GET",
            },
        )
    assert bad.headers.get("access-control-allow-origin") is None
