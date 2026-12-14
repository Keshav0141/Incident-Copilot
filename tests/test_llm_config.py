import os
import unittest
from unittest.mock import patch

from llm import get_llm


class LlmConfigurationTests(unittest.TestCase):
    def test_missing_zen_key_fails_closed_instead_of_using_mock(self):
        with patch.dict(os.environ, {"LLM_MODE": "", "LLM_PROVIDER": "zen", "OPENCODE_ZEN_API_KEY": ""}):
            with self.assertRaisesRegex(RuntimeError, "OPENCODE_ZEN_API_KEY"):
                get_llm()

    def test_mock_requires_explicit_mode(self):
        with patch.dict(os.environ, {"LLM_MODE": "mock", "OPENCODE_ZEN_API_KEY": ""}):
            self.assertEqual(type(get_llm()).__name__, "_MockLLM")

    def test_unknown_provider_fails_closed(self):
        with patch.dict(os.environ, {"LLM_MODE": "", "LLM_PROVIDER": "unknown", "OPENCODE_ZEN_API_KEY": "not-used"}):
            with self.assertRaisesRegex(RuntimeError, "Unsupported LLM_PROVIDER"):
                get_llm()

    def test_empty_model_is_rejected(self):
        with patch.dict(os.environ, {"LLM_MODE": "", "LLM_PROVIDER": "zen", "OPENCODE_ZEN_API_KEY": "not-used", "ZEN_MODEL_ID": ""}):
            with self.assertRaisesRegex(RuntimeError, "ZEN_MODEL_ID"):
                get_llm()


if __name__ == "__main__":
    unittest.main()
