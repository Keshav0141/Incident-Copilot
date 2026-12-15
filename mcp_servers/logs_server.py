"""FastMCP server exposing log search over seed_data/logs.jsonl."""

import json
import re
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



# Dependency identifiers worth following from one log line to others: hyphenated
# names with an infrastructure suffix (order-db, session-cache, edge-lb) and the values
# of host/db/pool/upstream/node style fields.
_COMPONENT_RE = re.compile(
    r"\b[a-z][a-z0-9]*(?:-[a-z0-9]+)*-(?:db|cache|lb|queue|broker|cluster|proxy)\b"
)
_FIELD_RE = re.compile(r"\b(?:host|db|database|pool|upstream|node|cluster|target)=([A-Za-z0-9._:-]{3,})")
EXPANSION_LIMIT = 6


def _format(e: dict) -> str:
    fil, ln = e.get("file", ""), e.get("line", "")
    return (
        f"{e.get('timestamp', '')} [{e.get('service', '')}] {e.get('level', '')} "
        f"{fil}:{ln} {e.get('message', '')} [log: {fil}:{ln}]"
    )


def _components(entries: list[dict], query_tokens: list[str]) -> list[str]:
    """Component identifiers mentioned in matched lines but absent from the query."""
    found: list[str] = []
    for e in entries:
        message = str(e.get("message", ""))
        candidates = _COMPONENT_RE.findall(message.lower()) + [
            value.split(":")[0].lower() for value in _FIELD_RE.findall(message)
        ]
        for candidate in candidates:
            if candidate not in found and not any(tok in candidate or candidate in tok for tok in query_tokens):
                found.append(candidate)
    return found[:5]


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

    lines = [_format(e) for e in top]
    header = f"Found {len(top)} matching log line(s) for query '{query}':"
    output = header + "\n" + "\n".join(lines)

    # Second pass: lines about components the matched lines mention (for example the
    # database behind a connection pool), so evidence that rules a component in or
    # out is retrieved even when it shares no words with the query.
    components = _components(top, tokens)
    if components:
        shown = {id(e) for e in top}
        related = []
        for e in entries:
            if id(e) in shown:
                continue
            haystack = f"{e.get('message', '')} {e.get('service', '')}".lower()
            hits = sum(1 for c in components if c in haystack)
            if hits:
                related.append((hits, e))
        related.sort(key=lambda item: item[0], reverse=True)
        extra = [e for _, e in related[:EXPANSION_LIMIT]]
        if extra:
            output += (
                f"\n\nRelated component lines (expanded from: {', '.join(components)}):\n"
                + "\n".join(_format(e) for e in extra)
            )
    return output


if __name__ == "__main__":
    mcp.run()
