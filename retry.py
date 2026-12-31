"""Reusable retry policy for transient LLM provider failures.

Provides bounded retries with linear backoff (default: 2s, 4s, 6s), optional
jitter, and support for the ``Retry-After`` response header.
"""

from __future__ import annotations

import logging
import random
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Callable, TypeVar

logger = logging.getLogger(__name__)

T = TypeVar("T")

# HTTP statuses that indicate a temporary provider/network failure.
RETRYABLE_STATUS_CODES = frozenset({408, 429, 500, 502, 503, 504, 529})

# Fallback detection when a provider error does not expose a numeric status.
RETRYABLE_ERROR_MARKERS = (
    "UNAVAILABLE",
    "RESOURCE_EXHAUSTED",
    "DEADLINE_EXCEEDED",
    "OVERLOADED",
    "HIGH DEMAND",
    "TEMPORARILY UNAVAILABLE",
    "SERVICE UNAVAILABLE",
    "TIMED OUT",
    "TIMEOUT",
    "CONNECTION",
)

_STATUS_ATTRS = ("code", "status_code", "http_status")


@dataclass(frozen=True)
class RetryPolicy:
    """Retry configuration shared by all LLM provider calls."""

    max_retries: int = 3
    base_delay: float = 2.0
    max_delay: float = 30.0
    jitter: float = 0.0

    def delay_for(self, retry_number: int, retry_after: float | None = None) -> float:
        """Delay before retry ``retry_number`` (1-based).

        Uses linear backoff by default (2s, 4s, 6s). A provider supplied
        ``Retry-After`` value takes precedence, capped by ``max_delay``.
        """
        if retry_after is not None:
            delay = max(0.0, retry_after)
        else:
            delay = self.base_delay * retry_number
        delay = min(delay, self.max_delay)
        if self.jitter > 0:
            delay += random.uniform(-self.jitter, self.jitter) * delay
            delay = max(0.0, delay)
        return delay


def _iter_error_chain(exc: BaseException):
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        yield current
        current = current.__cause__ or current.__context__


def _status_code_of(exc: BaseException) -> int | None:
    for attr in _STATUS_ATTRS:
        value = getattr(exc, attr, None)
        if isinstance(value, int):
            return value
        if isinstance(value, str) and value.strip().isdigit():
            return int(value.strip())
    response = getattr(exc, "response", None)
    if response is not None:
        value = getattr(response, "status_code", None)
        if isinstance(value, int):
            return value
    return None


def _retry_after_seconds(exc: BaseException) -> float | None:
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None)
    if not headers:
        return None
    value = headers.get("Retry-After") or headers.get("retry-after")
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        try:
            target = parsedate_to_datetime(str(value))
        except (TypeError, ValueError, IndexError):
            return None
        if target.tzinfo is None:
            target = target.replace(tzinfo=timezone.utc)
        return max(0.0, (target - datetime.now(timezone.utc)).total_seconds())


def is_retryable_error(exc: BaseException) -> bool:
    """Return True if ``exc`` (or its cause chain) is a transient failure."""
    for item in _iter_error_chain(exc):
        code = _status_code_of(item)
        if code in RETRYABLE_STATUS_CODES:
            return True
        message = str(item).upper()
        if any(marker in message for marker in RETRYABLE_ERROR_MARKERS):
            return True
        tokens = set(message.replace(":", " ").replace(",", " ").split())
        if tokens & {str(code) for code in RETRYABLE_STATUS_CODES}:
            return True
    return False


def retry_call(
    fn: Callable[[], T],
    *,
    policy: RetryPolicy | None = None,
    label: str = "LLM",
    retry_if: Callable[[BaseException], bool] = is_retryable_error,
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    """Call ``fn``, retrying transient errors according to ``policy``.

    Non-retryable errors and errors on the final attempt are re-raised
    unchanged so callers can surface the original provider message.
    """
    active_policy = policy or RetryPolicy()
    total_attempts = max(0, active_policy.max_retries) + 1
    for attempt in range(1, total_attempts + 1):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - classify before deciding
            last_attempt = attempt >= total_attempts
            if last_attempt or not retry_if(exc):
                raise
            retry_after = _retry_after_seconds(exc)
            delay = active_policy.delay_for(attempt, retry_after)
            logger.warning(
                "%s call failed with transient error (attempt %d/%d): %s "
                "- retrying in %.1fs",
                label,
                attempt,
                total_attempts,
                exc,
                delay,
            )
            sleep(delay)
    # Unreachable: the loop always returns or raises.
    raise RuntimeError(f"{label} call failed after {total_attempts} attempts.")
