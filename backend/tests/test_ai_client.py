"""Tests for NVIDIA Nemotron AI client wrapper."""

from types import SimpleNamespace
import httpx
import pytest
from openai import APIConnectionError, AuthenticationError, RateLimitError

from app.config import Settings
from app.services.ai_client import AIClientError, ask_ai_json


def _make_settings(api_key: str = "") -> Settings:
    return Settings(
        database_url="sqlite:///:memory:",
        cors_origins=["http://localhost:5173"],
        upload_dir="./uploads",
        nvidia_api_key=api_key,
        nvidia_base_url="https://integrate.api.nvidia.com/v1",
        nemotron_model="nvidia/llama-3.1-nemotron-70b-instruct",
    )


def _fake_completion(content: str):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
    )


class _StubClient:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = 0
        self.chat = SimpleNamespace(
            completions=SimpleNamespace(create=self._create)
        )

    def _create(self, **_kwargs):
        self.calls += 1
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def test_missing_api_key_raises_controlled_error():
    settings = _make_settings(api_key="")
    with pytest.raises(AIClientError) as exc_info:
        ask_ai_json("system", "user", settings=settings)

    assert exc_info.value.code == "missing_credentials"
    assert "NVIDIA_API_KEY" in exc_info.value.message


def test_strips_think_and_code_fences():
    settings = _make_settings(api_key="nvapi-test-secret-value")
    stub = _StubClient([
        _fake_completion(
            '<think>reasoning here</think>\n```json\n{"topic": "AVL", "score": 92}\n```'
        )
    ])

    result = ask_ai_json("system", "user", settings=settings, client=stub)
    assert result == {"topic": "AVL", "score": 92}
    assert stub.calls == 1


def test_malformed_json_triggers_single_retry():
    settings = _make_settings(api_key="nvapi-test-secret-value")
    stub = _StubClient([
        _fake_completion("not valid json at all"),
        _fake_completion('{"repaired": true}'),
    ])

    result = ask_ai_json("system", "user", settings=settings, client=stub)
    assert result == {"repaired": True}
    assert stub.calls == 2


def test_malformed_json_twice_raises_controlled_error():
    settings = _make_settings(api_key="nvapi-test-secret-value")
    stub = _StubClient([
        _fake_completion("bad 1"),
        _fake_completion("bad 2"),
    ])

    with pytest.raises(AIClientError) as exc_info:
        ask_ai_json("system", "user", settings=settings, client=stub)
    assert exc_info.value.code == "malformed_json"
    assert stub.calls == 2


def test_provider_errors_are_sanitized_without_leaking_keys(monkeypatch):
    monkeypatch.setattr("app.services.ai_client.time.sleep", lambda *_: None)
    settings = _make_settings(api_key="nvapi-super-secret-do-not-leak")
    req = httpx.Request("POST", "https://integrate.api.nvidia.com/v1/chat/completions")

    auth_resp = httpx.Response(401, request=req)
    auth_err = AuthenticationError("bad key nvapi-super-secret-do-not-leak", response=auth_resp, body=None)
    stub_auth = _StubClient([auth_err])
    with pytest.raises(AIClientError) as exc_auth:
        ask_ai_json("system", "user", settings=settings, client=stub_auth)
    assert exc_auth.value.code == "invalid_credentials"
    assert "nvapi-super-secret-do-not-leak" not in exc_auth.value.message

    rate_resp = httpx.Response(429, request=req)
    rate_err = RateLimitError("rate limit", response=rate_resp, body=None)
    stub_rate = _StubClient([rate_err, rate_err])  # one automatic retry
    with pytest.raises(AIClientError) as exc_rate:
        ask_ai_json("system", "user", settings=settings, client=stub_rate)
    assert exc_rate.value.code == "rate_limited"

    conn_err = APIConnectionError(request=req)
    stub_conn = _StubClient([conn_err, conn_err])  # one automatic retry
    with pytest.raises(AIClientError) as exc_conn:
        ask_ai_json("system", "user", settings=settings, client=stub_conn)
    assert exc_conn.value.code == "connection_error"
