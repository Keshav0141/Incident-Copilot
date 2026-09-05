"""FastMCP server exposing runbook retrieval from Chroma vectorstore (with keyword fallback)."""

import asyncio
import logging
import os
import re
from pathlib import Path

os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logging.getLogger("huggingface_hub").setLevel(logging.WARNING)
logging.getLogger("sentence_transformers").setLevel(logging.WARNING)
logging.getLogger("chromadb").setLevel(logging.WARNING)

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("docs-server")

CHROMA_DIR = Path(__file__).resolve().parent.parent / "chroma_runbooks"
RUNBOOKS_DIR = Path(__file__).resolve().parent.parent / "seed_data" / "runbooks"
COLLECTION_NAME = "runbooks"

_collection = None

HEADING_RE = re.compile(r"^(#{1,6})\s+(.+)$")


def _parse_runbooks():
    """Parse runbook markdown files into per-heading chunks."""
    chunks = []
    if not RUNBOOKS_DIR.exists():
        return chunks
    for md in sorted(RUNBOOKS_DIR.glob("*.md")):
        text = md.read_text(encoding="utf-8")
        lines = text.splitlines()
        heading = md.stem
        start_line = 1
        body_lines = []

        def flush(h, s, body):
            b = "\n".join(body).strip()
            if b:
                doc = f"# {h}\n\n{b}" if h != md.stem else b
                chunks.append({"filepath": md.name, "heading": h, "start_line": s, "text": doc})

        for idx, line in enumerate(lines, start=1):
            m = HEADING_RE.match(line)
            if m:
                flush(heading, start_line, body_lines)
                heading = m.group(2).strip()
                start_line = idx
                body_lines = []
            else:
                body_lines.append(line)
        flush(heading, start_line, body_lines)
    return chunks


def _keyword_search(query: str, k: int) -> str:
    chunks = _parse_runbooks()
    if not chunks:
        return f"No runbook chunks found in {RUNBOOKS_DIR}."
    tokens = [t.lower() for t in query.strip().split() if t]
    scored = []
    for ch in chunks:
        hay = f"{ch['heading']} {ch['text']}".lower()
        hits = sum(1 for tok in tokens if tok in hay)
        if hits:
            score = hits + (0.5 if hits == len(tokens) else 0)
            # bonus for heading match
            if any(tok in ch["heading"].lower() for tok in tokens):
                score += 0.3
            scored.append((score, ch))
    scored.sort(key=lambda x: x[0], reverse=True)
    top = [ch for _, ch in scored[:k]]
    if not top:
        return f"No runbook chunks matched query '{query}'."
    lines = []
    for ch in top:
        fp = ch["filepath"]
        heading = ch["heading"]
        start = ch["start_line"]
        anchor = heading.lower().replace(" ", "-").replace("/", "-") if heading else ""
        cite = f"[runbook: {fp}#{anchor}]" if anchor else f"[runbook: {fp}]"
        snippet = ch["text"][:500].replace("\n", " ")
        if len(ch["text"]) > 500:
            snippet += "..."
        lines.append(f"{fp}:{start} {cite}\n{snippet}")
    header = f"Found {len(top)} runbook chunk(s) for query '{query}':"
    return header + "\n\n" + "\n\n".join(lines)


def _get_collection():
    global _collection
    if _collection is not None:
        return _collection
    try:
        import chromadb
        from chromadb.utils import embedding_functions
    except ImportError:
        return None
    if not CHROMA_DIR.exists():
        return None
    ef = embedding_functions.SentenceTransformerEmbeddingFunction(
        model_name="sentence-transformers/all-MiniLM-L6-v2"
    )
    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    try:
        _collection = client.get_collection(name=COLLECTION_NAME, embedding_function=ef)
    except Exception:
        return None
    return _collection


@mcp.tool()
async def search_runbooks(query: str, k: int = 3) -> str:
    """Retrieve runbook chunks relevant to the query (keyword search).

    Uses keyword search (not Chroma embeddings) inside the MCP stdio
    subprocess. Reason: loading `sentence-transformers/all-MiniLM-L6-v2`
    inside the FastMCP event loop blocks the stdio transport on Windows
    (model load ~5-40s, deadlock with `asyncio.to_thread` + MCP keepalives;
    see `docs_debug.log` repro — `_get_collection` hangs at
    `SentenceTransformerEmbeddingFunction` >60s via MCP, but the same code
    succeeds in `asyncio.create_subprocess_exec` or direct
    `PersistentClient.query`). The Chroma store is still built by
    `ingest_docs.py` and is queryable directly — see `eval_vector.py`
    for the real vector-recall number.
    """
    if not query or not query.strip():
        return "No query provided. Provide keywords describing the incident."
    k = max(1, min(int(k), 8))
    return await asyncio.to_thread(_keyword_search, query, k)


if __name__ == "__main__":
    mcp.run()
