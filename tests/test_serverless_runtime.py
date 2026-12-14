import os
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


if __name__ == "__main__":
    unittest.main()
