"""Hybrid BM25 + Chroma retrieval with reciprocal-rank fusion.

The fusion score is a lightweight, deterministic reranker: candidates appearing
near the top of both lexical and semantic rankings receive higher scores.
"""

import math
import re
from collections import Counter


TOKEN_RE = re.compile(r"[a-z0-9_]+", re.IGNORECASE)


def tokenize(text: str) -> list[str]:
    return TOKEN_RE.findall((text or "").lower())


def _chunk_key(chunk: dict) -> str:
    return "|".join(
        str(chunk.get(field, ""))
        for field in ("filepath", "heading", "start_line")
    )


def bm25_rank(query: str, chunks: list[dict], k1: float = 1.5, b: float = 0.75) -> list[dict]:
    """Return chunks ordered by Okapi BM25 relevance."""
    if not chunks:
        return []
    query_terms = tokenize(query)
    if not query_terms:
        return []

    documents = [tokenize(f"{c.get('heading', '')} {c.get('text', '')}") for c in chunks]
    doc_lengths = [len(doc) for doc in documents]
    avgdl = sum(doc_lengths) / max(len(doc_lengths), 1)
    document_frequency = Counter()
    term_frequencies = []
    for doc in documents:
        frequencies = Counter(doc)
        term_frequencies.append(frequencies)
        document_frequency.update(frequencies.keys())

    scored = []
    total_docs = len(documents)
    for index, frequencies in enumerate(term_frequencies):
        score = 0.0
        for term in query_terms:
            tf = frequencies.get(term, 0)
            if not tf:
                continue
            df = document_frequency[term]
            idf = math.log(1 + (total_docs - df + 0.5) / (df + 0.5))
            denominator = tf + k1 * (
                1 - b + b * doc_lengths[index] / max(avgdl, 1.0)
            )
            score += idf * (tf * (k1 + 1)) / denominator
        if score > 0:
            scored.append((score, index))

    scored.sort(key=lambda item: (-item[0], item[1]))
    return [chunks[index] for _, index in scored]


def reciprocal_rank_fusion(
    ranked_lists: list[list[dict]], limit: int = 3, rrf_k: int = 60
) -> list[dict]:
    """Fuse ranked lists and return a stable final ranking."""
    scores: dict[str, float] = {}
    items: dict[str, dict] = {}
    for ranked in ranked_lists:
        for rank, item in enumerate(ranked, start=1):
            key = _chunk_key(item)
            items[key] = item
            scores[key] = scores.get(key, 0.0) + 1.0 / (rrf_k + rank)

    ordered = sorted(scores, key=lambda key: (-scores[key], key))
    result = []
    for key in ordered[: max(1, limit)]:
        item = dict(items[key])
        item["retrieval_score"] = round(scores[key], 6)
        result.append(item)
    return result


def hybrid_rank(
    query: str,
    chunks: list[dict],
    vector_ranked: list[dict] | None = None,
    limit: int = 3,
) -> list[dict]:
    """BM25 + optional vector retrieval, fused by reciprocal rank."""
    lexical = bm25_rank(query, chunks)
    ranked_lists = [lexical]
    if vector_ranked:
        ranked_lists.append(vector_ranked)
    return reciprocal_rank_fusion(ranked_lists, limit=limit)
