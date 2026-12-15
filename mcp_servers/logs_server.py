"""FastMCP server exposing log search over seed_data/logs.jsonl."""

import json
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from mcp_servers.data_paths import data_dir

mcp = FastMCP("logs-server")

LOGS_PATH = Path(__file__).resolve().parent.parent / "seed_data" / "logs.jsonl"


def _logs_path() -> Path:
    return data_dir() / "logs.jsonl"


def _load_logs():
    entries = []
    path = _logs_path()
    if not path.exists():
        return entries
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return entries


@mcp.tool()
def search_logs(query: str, limit: int = 20) -> str:
    """Search log lines for entries matching the query.

    Args:
        query: keywords to search (case-insensitive substring match over message, service, level, file).
        limit: max number of matching lines to return.

    Returns:
        Matching log lines formatted as 'timestamp [service] LEVEL file:line message',
        or a message if nothing matched.
    """
    entries = _load_logs()
    if not query or not query.strip():
        return "No query provided. Provide keywords such as 'timeout', 'OOM', 'connection refused', or 'NullPointer'."

    tokens = [t.lower() for t in query.strip().split() if t]
    scored = []
    for e in entries:
        haystack = " ".join(
            str(e.get(k, "")) for k in ("message", "service", "level", "file")
        ).lower()
        hits = sum(1 for tok in tokens if tok in haystack)
        if hits:
            # bonus if all tokens hit
            score = hits + (0.5 if hits == len(tokens) else 0)
            # prefer ERROR/FATAL over INFO/WARN
            if e.get("level") in ("ERROR", "FATAL"):
                score += 0.3
            scored.append((score, e))

    scored.sort(key=lambda x: x[0], reverse=True)
    top = [e for _, e in scored[: max(1, limit)]]
    if not top:
        return f"No log lines matched query '{query}'."

    lines = []
    for e in top:
        ts = e.get("timestamp", "")
        svc = e.get("service", "")
        lvl = e.get("level", "")
        fil = e.get("file", "")
        ln = e.get("line", "")
        msg = e.get("message", "")
        lines.append(f"{ts} [{svc}] {lvl} {fil}:{ln} {msg} [log: {fil}:{ln}]")
    header = f"Found {len(top)} matching log line(s) for query '{query}':"
    return header + "\n" + "\n".join(lines)


if __name__ == "__main__":
    mcp.run()
