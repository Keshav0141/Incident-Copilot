"""Tests for safe thread ID validation and memory configuration."""

import unittest

from memory import validate_session_id


class SessionMemoryTests(unittest.TestCase):
    def test_accepts_safe_session_id(self):
        self.assertEqual(validate_session_id("incident-2026:abc_123"), "incident-2026:abc_123")

    def test_rejects_path_traversal(self):
        with self.assertRaises(ValueError):
            validate_session_id("../../secrets")

    def test_rejects_empty_or_overlong_id(self):
        for value in ("", "x" * 65):
            with self.assertRaises(ValueError):
                validate_session_id(value)


if __name__ == "__main__":
    unittest.main()
