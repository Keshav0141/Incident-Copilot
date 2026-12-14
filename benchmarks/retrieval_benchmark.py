"""Compare BM25 and optional Chroma retrieval on the repository's 17 prompts.

Run: python benchmarks/retrieval_benchmark.py --k 3
Optional persisted Chroma index: --chroma-dir chroma_runbooks

Reports Recall@k, MRR and nDCG@k for expected runbook filenames. The existing
17 prompts contain paraphrase variants and are not independent incidents.
This benchmark measures retrieval only, not root-cause accuracy.
"""
import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from retrieval.hybrid import bm25_rank, reciprocal_rank_fusion


def parse_runbooks(directory: Path):
    chunks = []
    for path in sorted(directory.glob("*.md")):
        heading = path.stem
        start_line = 1
        body = []
        def flush():
            text = "\n".join(body).strip()
            if text:
                chunks.append({
                    "filepath": path.name, "heading": heading,
                    "start_line": start_line, "text": text,
                })
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if line.startswith("#"):
                flush()
                heading = line.lstrip("#").strip()
                start_line = number
                body = []
            else:
                body.append(line)
        flush()
    return chunks


def load_vector_collection(directory: Path):
    """Initialize Chroma and its embedding model once per benchmark run."""
    if not directory.exists():
        return None
    try:
        import chromadb
        from chromadb.utils import embedding_functions
        embedding = embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name="sentence-transformers/all-MiniLM-L6-v2"
        )
        client = chromadb.PersistentClient(path=str(directory))
        collection = client.get_collection("runbooks", embedding_function=embedding)
        return collection if collection.count() else None
    except Exception as exc:
        print(
            f"Vector retrieval unavailable ({type(exc).__name__}); "
            "vector/hybrid metrics omitted."
        )
        return None


def vector_rank(query, collection, limit: int):
    """Query an already initialized collection; never reload the model per prompt."""
    if collection is None:
        return None
    try:
        result = collection.query(
            query_texts=[query], n_results=min(limit, collection.count()),
            include=["documents", "metadatas"],
        )
        docs = (result.get("documents") or [[]])[0]
        metas = (result.get("metadatas") or [[]])[0]
        return [
            {"filepath": (meta or {}).get("filepath", ""),
             "heading": (meta or {}).get("heading", ""),
             "start_line": (meta or {}).get("start_line", 1),
             "text": doc or ""}
            for doc, meta in zip(docs, metas)
        ]
    except Exception as exc:
        print(
            f"Vector query failed ({type(exc).__name__}); "
            "vector/hybrid metrics omitted for this query."
        )
        return None


def reciprocal_rank(expected: str, ranked: list[dict]) -> float:
    for rank, item in enumerate(ranked, 1):
        if item.get("filepath", "").lower() == expected.lower():
            return 1.0 / rank
    return 0.0


def ndcg(expected: str, ranked: list[dict], k: int) -> float:
    for rank, item in enumerate(ranked[:k], 1):
        if item.get("filepath", "").lower() == expected.lower():
            return 1.0 / math.log2(rank + 1)
    return 0.0


def metrics(rows, key, k):
    available = [
        row["rankings"][key]
        for row in rows
        if key in row.get("rankings", {})
    ]
    n = len(available)
    return {
        "n_queries": n,
        "recall_at_k": sum(item["hit"] for item in available) / n if n else 0.0,
        "mrr": sum(item["rr"] for item in available) / n if n else 0.0,
        "ndcg_at_k": sum(item["ndcg"] for item in available) / n if n else 0.0,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--k", type=int, default=3)
    parser.add_argument("--chroma-dir", type=Path, default=ROOT / "chroma_runbooks")
    parser.add_argument("--output", type=Path, default=ROOT / "benchmarks" / "retrieval_results.json")
    args = parser.parse_args()
    k = max(1, min(args.k, 8))
    questions = json.loads((ROOT / "eval_questions.json").read_text(encoding="utf-8"))
    chunks = parse_runbooks(ROOT / "seed_data" / "runbooks")
    rows = []
    vector_collection = load_vector_collection(args.chroma_dir)
    vector_available = vector_collection is not None
    for question in questions:
        expected = next((s for s in question.get("expected_sources", []) if s.endswith(".md")), None)
        if not expected:
            continue
        query = question["incident"]
        lexical = bm25_rank(query, chunks)
        vector = vector_rank(query, vector_collection, max(k * 4, 12))
        rankings = {"bm25": lexical[:k]}
        if vector is not None:
            rankings["vector"] = vector[:k]
            rankings["hybrid_rrf"] = reciprocal_rank_fusion([lexical, vector], limit=k)
        row = {"id": question["id"], "expected_runbook": expected, "rankings": {}}
        for name, ranked in rankings.items():
            rank = reciprocal_rank(expected, ranked)
            row["rankings"][name] = {
                "hit": int(rank > 0), "rr": rank,
                "ndcg": ndcg(expected, ranked, k),
                "top_files": [item.get("filepath") for item in ranked],
            }
        rows.append(row)

    backend_names = sorted({name for row in rows for name in row["rankings"]})
    summary = {name: metrics(rows, name, k) for name in backend_names}
    output = {
        "k": k, "n_prompts": len(rows),
        "independence_warning": "17 prompts include correlated paraphrases; not 17 independent incidents.",
        "vector_index_available": vector_available,
        "metrics": summary, "cases": rows,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps({"n_prompts": len(rows), "metrics": summary,
                      "vector_index_available": vector_available}, indent=2))
    print(f"Detailed results written to {args.output}")


if __name__ == "__main__":
    main()
