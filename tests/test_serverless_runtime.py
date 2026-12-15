import os
import time
import unittest
from unittest.mock import patch

from graph.nodes import _call_mcp_tool


class ServerlessRuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def test_vercel_mcp_path_calls_tools_in_process(self):
        with patch.dict(os.environ, {"VERCEL": "1"}):
            with patch("mcp_servers.logs_server.search_logs", return_value="logs") as logs:
                result = await _call_mcp_tool("logs_server.py", "timeout", {"limit": 2})
        self.assertEqual(result, "logs")
        logs.assert_called_once_with("timeout", limit=2)

    async def test_runbook_timeout_falls_back_to_bm25(self):
        # The slow search must outlast the timeout by a wide margin: on a loaded CI
        # runner the event loop can wake late, and asyncio.wait_for returns a result
        # that finished in the meantime instead of timing out.
        with patch.dict(os.environ, {"VERCEL": "1", "RUNBOOK_RETRIEVAL_TIMEOUT_SECONDS": "0.05"}):
            with patch("mcp_servers.docs_server._hybrid_search", side_effect=lambda *_args: time.sleep(1.0)):
                with patch("mcp_servers.docs_server._keyword_search", return_value="bm25") as fallback:
                    result = await _call_mcp_tool("docs_server.py", "timeout", {"k": 3})
        self.assertEqual(result, "bm25")
        fallback.assert_called_once_with("timeout", 3, "vector timeout")


if __name__ == "__main__":
    unittest.main()
