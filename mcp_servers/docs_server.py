"""FastMCP server exposing hybrid BM25 + Chroma runbook retrieval."""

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

from mcp_servers.data_paths import data_dir, uses_default_corpus
from retrieval.hybrid import bm25_rank, hybrid_rank

mcp = FastMCP("docs-server")
CHROMA_DIR = Path(__file__).resolve().parent.parent / "chroma_runbooks"
RUNBOOKS_DIR = Path(__file__).resolve().parent.parent / "seed_data" / "runbooks"
COLLECTION_NAME = "runbooks"
_collection = None
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+)$")


def _parse_runbooks():
    """Parse runbook markdown files into per-heading chunks."""
    chunks = []
    runbooks_dir = data_dir() / "runbooks"
    if not runbooks_dir.exists():
        return chunks
    for md in sorted(runbooks_dir.glob("*.md")):
        lines = md.read_text(encoding="utf-8").splitlines()
        heading = md.stem
        start_line = 1
        body_lines = []

        def flush(current_heading, line_number, body):
            text = "\n".join(body).strip()
            if text:
                document = f"# {current_heading}\n\n{text}" if current_heading != md.stem else text
                chunks.append({
                    "filepath": md.name,
                    "heading": current_heading,
                    "start_line": line_number,
                    "text": document,
                })

        for index, line in enumerate(lines, start=1):
            match = HEADING_RE.match(line)
            if match:
                flush(heading, start_line, body_lines)
                heading = match.group(2).strip()
                start_line = index
                body_lines = []
            else:
                body_lines.append(line)
        flush(heading, start_line, body_lines)
    return chunks


def _keyword_search(query: str, k: int, reason: str = "vector unavailable") -> str:
    chunks = bm25_rank(query, _parse_runbooks())
    return _format_results(query, chunks[:k], mode=f"BM25 fallback ({reason})")


def _get_collection():
    """Load the persisted Chroma collection lazily; failure is handled by lexical fallback."""
    global _collection
    # Check the corpus before the cache: the persisted index covers seed_data/runbooks
    # only, and a process that served the default corpus earlier must not return its
    # cached index for another corpus.
    if not uses_default_corpus():
        return None
    if _collection is not None:
        return _collection
    try:
        import chromadb
        from chromadb.utils import embedding_functions
        if not CHROMA_DIR.exists():
            return None
        embedding = embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name="sentence-transformers/all-MiniLM-L6-v2"
        )
        client = chromadb.PersistentClient(path=str(CHROMA_DIR))
        _collection = client.get_collection(
            name=COLLECTION_NAME, embedding_function=embedding
        )
    except Exception as exc:
        logging.getLogger("docs-server").warning(
            "Vector index unavailable; using BM25 only: %s", type(exc).__name__
        )
        return None
    return _collection


def _vector_search(query: str, limit: int) -> list[dict]:
    collection = _get_collection()
    if collection is None:
        return []
    result = collection.query(
        query_texts=[query],
        n_results=min(max(limit, 1), max(collection.count(), 1)),
        include=["documents", "metadatas", "distances"],
    )
    documents = (result.get("documents") or [[]])[0]
    metadatas = (result.get("metadatas") or [[]])[0]
    ranked = []
    for document, metadata in zip(documents, metadatas):
        metadata = metadata or {}
        ranked.append({
            "filepath": metadata.get("filepath", ""),
            "heading": metadata.get("heading", ""),
            "start_line": metadata.get("start_line", 1),
            "text": document or "",
        })
    return ranked


def _hybrid_search(query: str, k: int) -> str:
    chunks = _parse_runbooks()
    if not chunks:
        return "No runbook chunks found in the configured corpus."
    lexical = bm25_rank(query, chunks)
    vector = _vector_search(query, max(k * 4, 12))
    if vector:
        retrieval_mode = os.getenv("RUNBOOK_RETRIEVAL_MODE", "vector").lower()
        if retrieval_mode == "hybrid":
            ranked = hybrid_rank(query, chunks, vector_ranked=vector, limit=k)
            mode = "BM25 + Chroma vector (RRF fusion)"
        else:
            ranked = vector[:k]
            mode = "Chroma vector"
    else:
        ranked = lexical[:k]
        mode = "BM25 (vector index unavailable)"
    return _format_results(query, ranked, mode=mode)


def _format_results(query: str, ranked: list[dict], mode: str) -> str:
    if not ranked:
        return f"No runbook chunks matched query '{query}'."
    lines = []
    for chunk in ranked:
        filepath = chunk["filepath"]
        heading = chunk["heading"]
        start = chunk["start_line"]
        anchor = heading.lower().replace(" ", "-").replace("/", "-") if heading else ""
        citation = f"[runbook: {filepath}#{anchor}]" if anchor else f"[runbook: {filepath}]"
        snippet = chunk["text"][:500].replace("\n", " ")
        if len(chunk["text"]) > 500:
            snippet += "..."
        score = chunk.get("retrieval_score")
        score_text = f" | fusion_score={score}" if score is not None else ""
        lines.append(f"{filepath}:{start} {citation}{score_text}\n{snippet}")
    return f"Found {len(ranked)} runbook chunk(s) using {mode} for query '{query}':\n\n" + "\n\n".join(lines)


@mcp.tool()
async def search_runbooks(query: str, k: int = 3) -> str:
    """Retrieve runbook chunks using BM25 and Chroma vector search with RRF fusion.

    The vector index is optional. If Chroma, its embedding model, or the persisted
    collection is unavailable, retrieval falls back to deterministic BM25.
    """
    if not query or not query.strip():
        return "No query provided. Provide keywords describing the incident."
    k = max(1, min(int(k), 8))
    try:
        # Model initialization and Chroma work stay off the MCP event loop.
        return await asyncio.wait_for(
            asyncio.to_thread(_hybrid_search, query, k),
            timeout=float(os.getenv("RUNBOOK_RETRIEVAL_TIMEOUT_SECONDS", "20")),
        )
    except asyncio.TimeoutError:
        logging.getLogger("docs-server").warning("Hybrid retrieval timed out; retrying with BM25.")
        return await asyncio.to_thread(_keyword_search, query, k, "vector timeout")
    except Exception as exc:
        logging.getLogger("docs-server").warning(
            "Hybrid retrieval failed (%s); retrying with BM25.", type(exc).__name__
        )
        return await asyncio.to_thread(_keyword_search, query, k, "vector error")


if __name__ == "__main__":
    mcp.run()
