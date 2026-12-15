"""Secret-safe Groq live smoke test; never prints the key or response."""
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
    if status == 401 or "authentication" in text or "unauthorized" in text:
        return "authentication_failure"
    if status == 403 or "forbidden" in text:
        return "authorization_failure"
    if status == 429 or "rate limit" in text or "429" in text:
        return "rate_limit_failure"
    if "model" in text and ("not found" in text or "unavailable" in text):
        return "model_unavailable"
    if "timeout" in text or "timed out" in text:
        return "timeout"
    if "connection" in text:
        return "connection_failure"
    return "provider_failure"


def main() -> int:
    load_dotenv()
    if os.getenv("LLM_PROVIDER", "groq").lower() != "groq":
        print("status=error\nprovider=groq\nerror_class=invalid_configuration\nexception_type=provider")
        return 2
    if os.getenv("LLM_MODE", "").lower() != "live" or not os.getenv("GROQ_API_KEY"):
        print("status=error\nprovider=groq\nerror_class=invalid_configuration\nexception_type=environment")
        return 2
    started = time.perf_counter()
    try:
        client = get_llm()
        response = client.invoke("Reply with exactly: GROQ_LIVE_TEST_SUCCESS")
        content = " ".join(str(getattr(response, "content", response)).split())
        if content != "GROQ_LIVE_TEST_SUCCESS":
            print("status=error\nprovider=groq\nerror_class=unexpected_response\nexception_type=validation")
            return 1
        print("status=success")
        print("provider=groq")
        print(f"model={os.getenv('GROQ_MODEL', os.getenv('GROQ_MODEL_ID', 'openai/gpt-oss-20b'))}")
        print(f"latency_ms={round((time.perf_counter() - started) * 1000, 2)}")
        print("response_validation=passed")
        return 0
    except Exception as exc:
        print("status=error\nprovider=groq")
        print(f"error_class={classify(exc)}")
        print(f"exception_type={type(exc).__name__}")
        print(f"latency_ms={round((time.perf_counter() - started) * 1000, 2)}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
