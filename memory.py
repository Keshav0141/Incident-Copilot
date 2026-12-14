"""Thread-scoped persistent LangGraph checkpointing."""

import os
import re
from pathlib import Path

from graph.build_graph import build_graph

SESSION_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")


def validate_session_id(value: str) -> str:
    """Validate an opaque session identifier; never use it as a filesystem path."""
    if not isinstance(value, str) or not SESSION_ID_RE.fullmatch(value):
        raise ValueError("session_id must be 1-64 safe ASCII letters, digits, '.', '_', ':', or '-'.")
    return value


def memory_database_path() -> Path:
    path = Path(os.getenv("INCIDENT_MEMORY_DB", "data/checkpoints.sqlite3")).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


async def run_investigation(initial: dict, session_id: str | None = None):
    """Run statelessly or with a persistent, thread-scoped SQLite checkpoint."""
    if os.getenv("VERCEL") and not os.getenv("INCIDENT_MEMORY_DB"):
        # Vercel functions do not provide durable local storage. Preserve the
        # caller's session ID at the API layer, but never attempt SQLite writes.
        session_id = None
    if session_id is None:
        return await build_graph().ainvoke(initial)

    session_id = validate_session_id(session_id)
    try:
        from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
    except ImportError as exc:
        raise RuntimeError(
            "Persistent sessions require langgraph-checkpoint-sqlite. "
            "Install the project requirements."
        ) from exc

    async with AsyncSqliteSaver.from_conn_string(str(memory_database_path())) as saver:
        graph = build_graph(checkpointer=saver)
        return await graph.ainvoke(
            initial,
            config={"configurable": {"thread_id": session_id}},
        )
