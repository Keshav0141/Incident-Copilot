"""Exercise real SQLite checkpointing and thread separation with a tiny graph."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from langgraph.graph import END, START, StateGraph
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from typing import TypedDict

import memory


class State(TypedDict, total=False):
    incident_description: str
    marker: str


def make_graph(checkpointer=None):
    graph = StateGraph(State)
    graph.add_node("mark", lambda state: {"marker": "seen:" + state["incident_description"]})
    graph.add_edge(START, "mark")
    graph.add_edge("mark", END)
    return graph.compile(checkpointer=checkpointer)


class PersistentThreadTests(unittest.IsolatedAsyncioTestCase):
    async def test_checkpoint_persists_and_threads_are_isolated(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "state.sqlite"
            with patch.object(memory, "memory_database_path", return_value=db), patch.object(
                memory, "build_graph", side_effect=make_graph
            ):
                first = await memory.run_investigation(
                    {"incident_description": "incident-A"}, session_id="thread-A"
                )
                second = await memory.run_investigation(
                    {"incident_description": "incident-B"}, session_id="thread-B"
                )
                resumed = await memory.run_investigation(
                    {"incident_description": "incident-A-followup"}, session_id="thread-A"
                )

            self.assertEqual(first["marker"], "seen:incident-A")
            self.assertEqual(second["marker"], "seen:incident-B")
            self.assertEqual(resumed["marker"], "seen:incident-A-followup")
            self.assertNotEqual(first["marker"], second["marker"])


if __name__ == "__main__":
    unittest.main()
