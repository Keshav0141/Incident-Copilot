"""FastMCP server exposing mock GitHub issue search over seed_data/issues.json."""

import json
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from mcp_servers.data_paths import data_dir

mcp = FastMCP("github-server")

ISSUES_PATH = Path(__file__).resolve().parent.parent / "seed_data" / "issues.json"


def _issues_path() -> Path:
    return data_dir() / "issues.json"


def _load_issues():
    path = _issues_path()
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return json.load(f)


@mcp.tool()
def search_issues(query: str) -> str:
    """Search mock GitHub issues for entries matching the query.

    Args:
        query: keywords to search (case-insensitive match over title, body, labels, resolution).

    Returns:
        Matching issues as 'title | url | snippet', or a message if nothing matched.
    """
    issues = _load_issues()
    if not query or not query.strip():
        return "No query provided. Provide keywords such as 'timeout', 'OOM', 'connection refused', or 'NullPointer'."

    tokens = [t.lower() for t in query.strip().split() if t]
    scored = []
    for iss in issues:
        haystack = " ".join(
            [
                str(iss.get("title", "")),
                str(iss.get("body", "")),
                str(iss.get("resolution", "")),
                " ".join(iss.get("labels", [])),
            ]
        ).lower()
        hits = sum(1 for tok in tokens if tok in haystack)
        if hits:
            score = hits + (0.5 if hits == len(tokens) else 0)
            scored.append((score, iss))

    scored.sort(key=lambda x: x[0], reverse=True)
    top = [iss for _, iss in scored[:8]]
    if not top:
        return f"No issues matched query '{query}'."

    lines = []
    for iss in top:
        num = iss.get("number", "?")
        title = iss.get("title", "")
        url = iss.get("url", "")
        body = iss.get("body", "")
        snippet = body[:220].replace("\n", " ")
        if len(body) > 220:
            snippet += "..."
        resolution = iss.get("resolution", "")
        lines.append(
            f"#{num} {title} | {url} | {snippet} | resolution: {resolution} [issue: #{num}]"
        )
    header = f"Found {len(top)} matching issue(s) for query '{query}':"
    return header + "\n" + "\n".join(lines)


if __name__ == "__main__":
    mcp.run()
