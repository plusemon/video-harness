"""Tests for the shared LLM retry helper."""

from __future__ import annotations

import unittest

from retry import RetryPolicy, is_retryable_error, retry_call


class _FakeAPIError(Exception):
    def __init__(self, message: str, code: int | None = None, headers: dict | None = None):
        super().__init__(message)
        self.code = code
        if headers is not None:
            self.response = type("Response", (), {"status_code": code, "headers": headers})()


class TestRetryHelper(unittest.TestCase):
    def test_retries_503_with_linear_backoff_then_succeeds(self) -> None:
        calls: list[int] = []
        delays: list[float] = []

        def fn():
            calls.append(1)
            if len(calls) < 4:
                raise _FakeAPIError(
                    "503 UNAVAILABLE: This model is currently experiencing high demand."
                )
            return "ok"

        result = retry_call(fn, label="Gemini", sleep=delays.append)
        self.assertEqual(result, "ok")
        self.assertEqual(len(calls), 4)
        self.assertEqual(delays, [2.0, 4.0, 6.0])

    def test_raises_original_error_after_exhausting_retries(self) -> None:
        delays: list[float] = []

        def fn():
            raise _FakeAPIError("503 UNAVAILABLE: overloaded", code=503)

        with self.assertRaises(_FakeAPIError) as ctx:
            retry_call(fn, policy=RetryPolicy(max_retries=2), sleep=delays.append)
        self.assertIn("UNAVAILABLE", str(ctx.exception))
        self.assertEqual(delays, [2.0, 4.0])

    def test_does_not_retry_non_transient_errors(self) -> None:
        delays: list[float] = []
        calls: list[int] = []

        def fn():
            calls.append(1)
            raise _FakeAPIError("400 INVALID_ARGUMENT: bad API key", code=400)

        with self.assertRaises(_FakeAPIError):
            retry_call(fn, sleep=delays.append)
        self.assertEqual(len(calls), 1)
        self.assertEqual(delays, [])

    def test_honors_retry_after_header_and_caps_delay(self) -> None:
        delays: list[float] = []
        calls: list[int] = []

        def fn():
            calls.append(1)
            if len(calls) == 1:
                raise _FakeAPIError(
                    "429 RESOURCE_EXHAUSTED", code=429, headers={"Retry-After": "5"}
                )
            return "ok"

        result = retry_call(
            fn,
            policy=RetryPolicy(max_retries=1, max_delay=30),
            sleep=delays.append,
        )
        self.assertEqual(result, "ok")
        self.assertEqual(delays, [5.0])

    def test_delay_is_capped_by_max_delay(self) -> None:
        policy = RetryPolicy(base_delay=2, max_delay=5)
        self.assertEqual(policy.delay_for(1), 2)
        self.assertEqual(policy.delay_for(2), 4)
        self.assertEqual(policy.delay_for(3), 5)

    def test_classifies_common_provider_errors(self) -> None:
        self.assertTrue(is_retryable_error(_FakeAPIError("503 UNAVAILABLE")))
        self.assertTrue(is_retryable_error(_FakeAPIError("overloaded", code=503)))
        self.assertTrue(is_retryable_error(_FakeAPIError("RESOURCE_EXHAUSTED")))
        self.assertTrue(is_retryable_error(_FakeAPIError("timed out")))
        self.assertFalse(is_retryable_error(_FakeAPIError("401 UNAUTHENTICATED", code=401)))
        self.assertFalse(is_retryable_error(_FakeAPIError("invalid json")))


if __name__ == "__main__":
    unittest.main()
