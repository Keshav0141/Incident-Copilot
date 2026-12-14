"""Minimal, secret-safe OpenCode Zen live smoke test."""
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv
from llm import get_llm

def classify(exc: Exception) -> str:
    status = getattr(exc, "status_code", None)
    text = str(exc).lower()
    if status in (401, 403) or "authentication" in text or "unauthorized" in text:
        return "authentication_or_authorization"
    if status == 429 or "rate limit" in text or "429" in text:
        return "rate_limit"
    if "timeout" in text or "timed out" in text:
        return "timeout"
    if "model" in text and ("not found" in text or "unavailable" in text):
        return "model_configuration"
    return "provider_error"

def main() -> int:
    load_dotenv()
    if os.getenv("LLM_PROVIDER", "zen").lower() != "zen":
        print("status=blocked reason=LLM_PROVIDER must be zen"); return 2
    if os.getenv("LLM_MODE", "").lower() == "mock":
        print("status=blocked reason=LLM_MODE=mock; use a process-only live override"); return 2
    if not os.getenv("OPENCODE_ZEN_API_KEY"):
        print("status=blocked reason=OPENCODE_ZEN_API_KEY is not configured"); return 2
    started = time.perf_counter()
    try:
        client = get_llm()
        response = client.invoke("Reply with exactly: ZEN_LIVE_TEST_SUCCESS")
        content = str(getattr(response, "content", response))
        print("status=success")
        print("provider=zen")
        print(f"model={os.getenv('ZEN_MODEL_ID', 'mimo-v2.5-free')}")
        print(f"latency_ms={round((time.perf_counter() - started) * 1000, 2)}")
        print(f"response_length={len(content)}")
        return 0
    except Exception as exc:
        print("status=error")
        print("provider=zen")
        print(f"error_class={classify(exc)}")
        print(f"exception_type={type(exc).__name__}")
        print(f"latency_ms={round((time.perf_counter() - started) * 1000, 2)}")
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
