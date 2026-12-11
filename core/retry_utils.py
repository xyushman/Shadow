"""Helpers for handling provider rate limits (HTTP 429).

Kept as small, pure functions so they can be unit tested without any network
access or provider SDK objects.
"""

from __future__ import annotations

import random
import re
from typing import Any, Optional

try:  # openai v1 exposes typed errors; fall back gracefully if absent.
    from openai import APIStatusError, RateLimitError
except Exception:  # pragma: no cover - openai is a hard dependency in practice
    APIStatusError = None  # type: ignore
    RateLimitError = None  # type: ignore

_RATE_LIMIT_MARKERS = (
    "rate limit",
    "rate_limit",
    "ratelimit",
    "quota",
    "too many requests",
    "resource_exhausted",
    "429",
)

_RETRY_IN_RE = re.compile(r"retry in ([\d.]+)\s*s", re.IGNORECASE)
_RETRY_DELAY_RE = re.compile(r"retry_delay\s*\{[^}]*seconds:\s*([\d.]+)", re.IGNORECASE)


def error_status_code(exc: Any) -> Optional[int]:
    """Best-effort extraction of an HTTP status code from an SDK exception."""
    code = getattr(exc, "status_code", None)
    if isinstance(code, int):
        return code
    response = getattr(exc, "response", None)
    response_code = getattr(response, "status_code", None)
    if isinstance(response_code, int):
        return response_code
    return None


def is_rate_limit_error(exc: Any) -> bool:
    """Return True when *exc* represents a rate limit / quota exhaustion."""
    if RateLimitError is not None and isinstance(exc, RateLimitError):
        return True
    if error_status_code(exc) == 429:
        return True
    message = str(exc).lower()
    return any(marker in message for marker in _RATE_LIMIT_MARKERS)


def is_auth_error(exc: Any) -> bool:
    """True for a bad/expired/revoked key (401/403, "invalid api key").

    These are permanent until the user edits the key, so the caller should skip
    the provider instead of retrying it on the next question.
    """
    if error_status_code(exc) in (401, 403):
        return True
    message = str(exc).lower()
    return any(marker in message for marker in (
        "invalid api key", "invalid_api_key", "incorrect api key",
        "unauthorized", "authentication", "permission denied",
        "api key not valid", "invalid key",
    ))


def is_model_error(exc: Any) -> bool:
    """True when the provider says this model does not exist (404).

    Rotating keys cannot help: every key gets the same 404. The caller should
    skip the model, not the whole provider.
    """
    if error_status_code(exc) == 404:
        return True
    message = str(exc).lower()
    if "model" in message and (
        "not found" in message or "not exist" in message or "unavailable" in message
    ):
        return True
    return any(marker in message for marker in (
        "model not found", "model_not_found", "does not exist",
        "unknown model", "no such model", "not a valid model",
    ))


def is_transient_error(exc: Any) -> bool:
    """True for an overloaded / unavailable provider (5xx).

    The model is fine and the key is fine; the host is busy. Retrying another
    key of the same model is pointless, so the caller parks just that model
    for a few seconds and moves on.
    """
    if error_status_code(exc) in (500, 502, 503, 504):
        return True
    message = str(exc).lower()
    return any(marker in message for marker in (
        "service unavailable", "overloaded", "internal server error",
        "bad gateway", "gateway timeout", "temporarily unavailable",
        "server_error", "error code: 500", "error code: 502",
        "error code: 503", "error code: 504",
    ))


def is_payment_error(exc: Any) -> bool:
    """True when the account cannot pay for the request (402 / out of credits)."""
    if error_status_code(exc) == 402:
        return True
    message = str(exc).lower()
    return any(marker in message for marker in (
        "payment required", "insufficient credit", "insufficient_quota",
        "requires more credits", "billing",
    ))


def retry_after_seconds(exc: Any) -> Optional[float]:
    """Parse a retry delay (seconds) from headers or the error message."""
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None)
    if headers is not None:
        raw = None
        try:
            raw = headers.get("retry-after")
        except Exception:
            raw = None
        if raw is not None:
            try:
                return max(0.0, float(str(raw).strip()))
            except (TypeError, ValueError):
                pass

    message = str(exc)
    match = _RETRY_IN_RE.search(message) or _RETRY_DELAY_RE.search(message)
    if match:
        try:
            return max(0.0, float(match.group(1)))
        except (TypeError, ValueError):
            return None
    return None


def backoff_seconds(attempt: int, base: float = 1.0, cap: float = 30.0, jitter: bool = True) -> float:
    """Exponential backoff for the given 1-based attempt, with optional jitter."""
    exponent = max(0, attempt - 1)
    delay = min(cap, base * (2 ** exponent))
    if jitter:
        delay += random.uniform(0, delay * 0.25)
    return delay


def cooldown_seconds(exc: Any, attempt: int, minimum: float = 1.0, maximum: float = 300.0) -> float:
    """How long a key should be skipped after *exc*.

    Prefers the server-provided retry delay; otherwise falls back to exponential
    backoff. The result is clamped to ``[minimum, maximum]`` so a broken or
    missing value cannot cause an unbounded sleep or a tight retry loop.
    """
    parsed = retry_after_seconds(exc)
    if parsed is None:
        parsed = backoff_seconds(attempt, base=minimum, cap=maximum)
    return max(minimum, min(maximum, parsed))
