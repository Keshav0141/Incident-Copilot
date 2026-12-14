"""Tests for bounded provider retry behavior."""

import os
import unittest
from unittest.mock import patch

from llm import _is_retryable, _provider_timeout, invoke_llm


class _Response:
    content = "ok"


class _FlakyLLM:
    def __init__(self, failures):
        self.failures = failures
        self.calls = 0

    def invoke(self, _prompt):
        self.calls += 1
        if self.calls <= self.failures:
            raise RuntimeError("HTTP 503 service unavailable")
        return _Response()


class LLMResilienceTests(unittest.TestCase):
    def test_retries_transient_provider_errors_then_succeeds(self):
        llm = _FlakyLLM(failures=2)
        with patch.dict(os.environ, {"LLM_MAX_ATTEMPTS": "3", "LLM_RETRY_BASE_SECONDS": "0"}), \
             patch("llm.time.sleep") as sleep:
            self.assertEqual(invoke_llm(llm, "test"), "ok")
        self.assertEqual(llm.calls, 3)
        self.assertEqual(sleep.call_count, 2)

    def test_does_not_retry_non_transient_errors(self):
        class BadRequest:
            def invoke(self, _prompt):
                raise RuntimeError("HTTP 400 invalid request")

        with patch.dict(os.environ, {"LLM_MAX_ATTEMPTS": "4"}), \
             patch("llm.time.sleep") as sleep:
            with self.assertRaisesRegex(RuntimeError, "400"):
                invoke_llm(BadRequest(), "test")
        sleep.assert_not_called()

    def test_retryable_status_codes(self):
        class RateLimitError(Exception):
            status_code = 429

        self.assertTrue(_is_retryable(RateLimitError("limited")))
        self.assertFalse(_is_retryable(RuntimeError("bad input")))

    def test_provider_timeout_must_be_positive(self):
        with patch.dict(os.environ, {"LLM_REQUEST_TIMEOUT_SECONDS": "0"}):
            with self.assertRaises(ValueError):
                _provider_timeout()


if __name__ == "__main__":
    unittest.main()
