"""NVIDIA Nemotron OpenAI-compatible client wrapper for structured JSON outputs."""

import json
import logging
import re
import time
from typing import Any

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    OpenAI,
    RateLimitError,
)

from ..config import Settings, get_settings


_LOG = logging.getLogger("aceos.ai")


class AIClientError(Exception):
    """Sanitized AI client error safe to surface as structured error metadata."""

    def __init__(self, code: str, message: str) -> None:
        # Always leave a trace in the server logs: callers often catch this and fall back.
        _LOG.warning("AI call failed (%s): %s", code, message)
        super().__init__(message)
        self.code = code
        self.message = message


def _strip_think_and_fences(raw_text: str) -> str:
    """Remove optional <think> blocks and markdown code fences before JSON parsing."""
    cleaned = re.sub(r"<think>.*?</think>", "", raw_text, flags=re.DOTALL | re.IGNORECASE).strip()
    fence_match = re.search(r"```(?:json)?\s*(.*?)```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1).strip()
    return cleaned


def _parse_json_object(raw_text: str) -> dict[str, Any]:
    """Parse strict JSON object from model output, raising ValueError if invalid."""
    cleaned = _strip_think_and_fences(raw_text)
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        # Some models wrap the JSON in prose: take the outermost {...} block.
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start == -1 or end <= start:
            raise
        parsed = json.loads(cleaned[start : end + 1])
    if not isinstance(parsed, dict):
        raise ValueError("Expected a top-level JSON object.")
    return parsed


MIN_COMPLETION_TOKENS = 2500

_CLIENT_CACHE: dict[tuple[str, str, float], OpenAI] = {}


def _build_client(settings: Settings) -> OpenAI:
    if not settings.nvidia_api_key:
        raise AIClientError(
            code="missing_credentials",
            message="NVIDIA_API_KEY is not configured. Sample mode remains available without an API key.",
        )
    cache_key = (settings.nvidia_base_url, settings.nvidia_api_key, float(settings.ai_timeout_seconds))
    cached = _CLIENT_CACHE.get(cache_key)
    if cached is not None:
        return cached
    if len(_CLIENT_CACHE) >= 8:
        _CLIENT_CACHE.clear()
    client = OpenAI(
        base_url=settings.nvidia_base_url,
        api_key=settings.nvidia_api_key,
        timeout=settings.ai_timeout_seconds,
    )
    _CLIENT_CACHE[cache_key] = client
    return client


def _error_detail(exc: Exception, settings: Settings) -> str:
    """Provider's own explanation of an error (e.g. 'model not found'), with the API key removed."""
    text = ""
    response = getattr(exc, "response", None)
    if response is not None:
        try:
            text = response.text
        except Exception:
            text = ""
    if not text:
        text = str(getattr(exc, "message", "") or exc)
    key = settings.nvidia_api_key or ""
    if key:
        text = text.replace(key, "[hidden]")
    return " ".join(text.split())[:300]


def _request_completion(
    client: OpenAI,
    settings: Settings,
    system_prompt: str,
    user_prompt: str,
    use_json_format: bool,
    max_tokens: int | None = None,
) -> str:
    """Call chat.completions.create and return message.content string."""
    kwargs: dict[str, Any] = {
        "model": settings.nemotron_model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": settings.ai_temperature,
        # Gemini "thinking" tokens count against max_tokens; a small cap can leave an empty answer.
        "max_tokens": max(max_tokens or settings.ai_max_tokens, MIN_COMPLETION_TOKENS),
        "timeout": settings.ai_timeout_seconds,
    }
    if use_json_format:
        kwargs["response_format"] = {"type": "json_object"}
    effort = settings.ai_reasoning_effort
    if not effort and "generativelanguage.googleapis.com" in (settings.nvidia_base_url or ""):
        # Gemini "thinking" models: keep thinking short so the answer is not cut off / slow.
        effort = "low"
    if effort:
        kwargs["reasoning_effort"] = effort

    started = time.monotonic()
    try:
        response = client.chat.completions.create(**kwargs)
    except BadRequestError as exc:
        _LOG.warning("AI provider rejected the request (400): %s", _error_detail(exc, settings))
        # Retry with a plainer request: no optional parameters, smaller answer, default temperature.
        for key in ("response_format", "reasoning_effort", "temperature"):
            kwargs.pop(key, None)
        kwargs["max_tokens"] = min(int(kwargs["max_tokens"]), 1024)
        try:
            response = client.chat.completions.create(**kwargs)
        except BadRequestError as exc2:
            raise AIClientError(
                "bad_request",
                f"AI provider rejected the request (HTTP 400): {_error_detail(exc2, settings)}",
            ) from exc2

    elapsed = time.monotonic() - started
    if elapsed > 8:
        logging.getLogger("aceos.ai").warning(
            "Slow AI call: %.1fs (model=%s, max_tokens=%s)",
            elapsed,
            settings.nemotron_model,
            kwargs.get("max_tokens"),
        )

    if not response.choices:
        raise AIClientError("empty_response", "AI provider returned no completion choices.")

    content = response.choices[0].message.content
    if not content or not isinstance(content, str):
        raise AIClientError("empty_response", "AI provider returned empty message content.")
    return content


def ask_ai_json(
    system_prompt: str,
    user_prompt: str,
    settings: Settings | None = None,
    client: OpenAI | None = None,
    max_tokens: int | None = None,
    retry: bool = True,
) -> dict[str, Any]:
    """
    Query NVIDIA Nemotron via the OpenAI-compatible API and return a parsed JSON dict.

    Capability & fallback behavior:
    - Does not assume native tool/function calling or unverified chat_template_kwargs.
    - Uses response_format={"type": "json_object"} only when AI_USE_JSON_RESPONSE_FORMAT=true,
      and falls back automatically if the selected model rejects response_format.
    - Performs one controlled retry if the first response is malformed JSON.
    - Converts credential, rate-limit, timeout, and connection failures into sanitized AIClientError.
    """
    cfg = settings or get_settings()
    openai_client = client or _build_client(cfg)

    json_instruction = (
        f"{system_prompt.strip()}\n\n"
        "Respond with a single valid JSON object only. Do not wrap in prose."
    )

    def _first_call() -> str:
        return _request_completion(
            openai_client,
            cfg,
            json_instruction,
            user_prompt,
            use_json_format=cfg.ai_use_json_response_format,
            max_tokens=max_tokens,
        )

    try:
        try:
            raw_first = _first_call()
        except (APITimeoutError, APIConnectionError, RateLimitError) as first_exc:
            if not retry:
                raise
            # One quick retry for temporary problems (slow model, brief rate limit).
            _LOG.warning("AI call hit %s, retrying once", type(first_exc).__name__)
            time.sleep(2.0)
            raw_first = _first_call()
    except AIClientError:
        raise
    except AuthenticationError as exc:
        raise AIClientError(
            "invalid_credentials",
            "AI authentication failed. Check NVIDIA_API_KEY (your AI key) in the backend environment.",
        ) from exc
    except RateLimitError as exc:
        raise AIClientError(
            "rate_limited",
            "NVIDIA API rate limit reached. Please retry shortly.",
        ) from exc
    except APITimeoutError as exc:
        raise AIClientError(
            "timeout",
            "NVIDIA API request timed out.",
        ) from exc
    except APIConnectionError as exc:
        raise AIClientError(
            "connection_error",
            "Unable to reach NVIDIA API endpoint.",
        ) from exc
    except APIStatusError as exc:
        raise AIClientError(
            "provider_error",
            f"AI provider returned an error (HTTP {exc.status_code}): {_error_detail(exc, cfg)}",
        ) from exc

    try:
        return _parse_json_object(raw_first)
    except (ValueError, json.JSONDecodeError):
        # One controlled retry asking the model to repair/re-emit valid JSON
        retry_prompt = (
            f"Original request:\n{user_prompt}\n\n"
            "Your previous response was not valid JSON. Return ONLY a valid JSON object."
        )
        try:
            raw_retry = _request_completion(
                openai_client,
                cfg,
                json_instruction,
                retry_prompt,
                use_json_format=cfg.ai_use_json_response_format,
            )
            return _parse_json_object(raw_retry)
        except AIClientError:
            raise
        except (ValueError, json.JSONDecodeError) as exc:
            raise AIClientError(
                "malformed_json",
                "AI response could not be parsed as valid JSON after one retry.",
            ) from exc
        except (AuthenticationError, RateLimitError, APITimeoutError, APIConnectionError, APIStatusError) as exc:
            raise AIClientError(
                "provider_error",
                "AI provider error occurred during JSON repair retry.",
            ) from exc
