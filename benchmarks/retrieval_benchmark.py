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
import time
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


def load_vector_collection(directory: Path, diagnostics: dict | None = None):
    """Initialize Chroma and its embedding model once per benchmark run."""
    if not directory.exists():
        if diagnostics is not None:
            diagnostics["failure"] = "index directory is missing"
        return None
    try:
        import chromadb
        from chromadb.utils import embedding_functions
        embedding = embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name="sentence-transformers/all-MiniLM-L6-v2"
        )
        client = chromadb.PersistentClient(path=str(directory))
        collection = client.get_collection("runbooks", embedding_function=embedding)
        if not collection.count():
            if diagnostics is not None:
                diagnostics["failure"] = "runbooks collection is empty"
            return None
        return collection
    except Exception as exc:
        if diagnostics is not None:
            diagnostics["failure"] = type(exc).__name__
        print(
            f"Vector retrieval unavailable ({type(exc).__name__}); "
            "vector/hybrid metrics omitted."
        )
        return None


def vector_rank(query, collection, limit: int, diagnostics: dict | None = None):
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
        if diagnostics is not None:
            diagnostics.setdefault("failures", []).append(type(exc).__name__)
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


def ranked_metrics(rows, key: str, cutoffs=(1, 3, 5)):
    """Calculate metrics for a single expected runbook at several cutoffs."""
    result = {}
    all_positions = [
        row["rankings"][key].get("expected_rank")
        for row in rows if key in row.get("rankings", {})
    ]
    result["mrr"] = (
        sum(1 / position for position in all_positions
            if position is not None and position <= max(cutoffs)) / len(all_positions)
        if all_positions else 0.0
    )
    for cutoff in cutoffs:
        positions = all_positions
        hits = [position is not None and position <= cutoff for position in positions]
        result[f"recall_at_{cutoff}"] = sum(hits) / len(hits) if hits else 0.0
        if cutoff in (3, 5):
            result[f"ndcg_at_{cutoff}"] = (
                sum(1 / math.log2(position + 1) for position, hit in zip(positions, hits) if hit)
                / len(hits) if hits else 0.0
            )
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--k", type=int, default=3)
    parser.add_argument("--chroma-dir", type=Path, default=ROOT / "chroma_runbooks")
    parser.add_argument("--output", type=Path, default=ROOT / "benchmarks" / "retrieval_results.json")
    args = parser.parse_args()
    k = max(1, min(args.k, 8))
    max_k = max(k, 5)
    questions = json.loads((ROOT / "eval_questions.json").read_text(encoding="utf-8"))
    chunks = parse_runbooks(ROOT / "seed_data" / "runbooks")
    rows = []
    vector_diagnostics = {}
    initialization_started = time.perf_counter()
    vector_collection = load_vector_collection(args.chroma_dir, vector_diagnostics)
    initialization_seconds = time.perf_counter() - initialization_started
    vector_available = vector_collection is not None
    latencies = {"bm25": [], "vector": [], "hybrid_rrf": []}
    failures = {"bm25": 0, "vector": 0, "hybrid_rrf": 0}
    for question in questions:
        expected = next((s for s in question.get("expected_sources", []) if s.endswith(".md")), None)
        if not expected:
            continue
        query = question["incident"]
        query_failures = {}
        started = time.perf_counter()
        lexical = bm25_rank(query, chunks)
        bm25_seconds = time.perf_counter() - started
        latencies["bm25"].append(bm25_seconds)
        rankings = {"bm25": lexical[:max_k]}
        vector_seconds = None
        if vector_available:
            vector_started = time.perf_counter()
            vector = vector_rank(query, vector_collection, max(max_k * 4, 12), query_failures)
            vector_seconds = time.perf_counter() - vector_started
            latencies["vector"].append(vector_seconds)
            if vector is None:
                failures["vector"] += 1
                failures["hybrid_rrf"] += 1
                query_failures["vector"] = "query failed"
            else:
                rankings["vector"] = vector[:max_k]
                fusion_started = time.perf_counter()
                rankings["hybrid_rrf"] = reciprocal_rank_fusion(
                    [lexical, vector], limit=max_k
                )
                fusion_seconds = time.perf_counter() - fusion_started
                latencies["hybrid_rrf"].append(bm25_seconds + vector_seconds + fusion_seconds)
        row = {"id": question["id"], "expected_runbook": expected, "rankings": {}}
        for name, ranked in rankings.items():
            position = next((i for i, item in enumerate(ranked, 1)
                             if item.get("filepath", "").lower() == expected.lower()), None)
            row["rankings"][name] = {
                "hit": int(position is not None and position <= k),
                "rr": 1 / position if position and position <= k else 0.0,
                "ndcg": 1 / math.log2(position + 1) if position and position <= k else 0.0,
                "expected_rank": position,
                "top_files": [item.get("filepath") for item in ranked[:max_k]],
            }
        row["failures"] = query_failures
        rows.append(row)

    backend_names = sorted({name for row in rows for name in row["rankings"]})
    summary = {name: metrics(rows, name, k) for name in backend_names}
    metric_names = ["bm25"] + (["vector", "hybrid_rrf"] if vector_available else [])
    latency_summary = {}
    for name in metric_names:
        samples = latencies[name]
        latency_summary[name] = {
            "mean_ms": round(sum(samples) * 1000 / len(samples), 3) if samples else None,
            "first_query_ms": round(samples[0] * 1000, 3) if samples else None,
            "steady_state_mean_ms": (
                round(sum(samples[1:]) * 1000 / len(samples[1:]), 3)
                if len(samples) > 1 else None
            ),
            "failure_rate": failures[name] / len(rows) if rows else 0.0,
            "failures": failures[name],
        }
    output = {
        "k": k, "n_prompts": len(rows),
        "independence_warning": "17 prompts include correlated paraphrases; not 17 independent incidents.",
        "vector_index_available": vector_available,
        "metrics": summary,
        "metrics_by_k": {name: ranked_metrics(rows, name) for name in metric_names},
        "latency_and_failures": latency_summary,
        "vector_initialization_seconds": round(initialization_seconds, 3),
        "vector_initialization_failure": vector_diagnostics.get("failure"),
        "cases": rows,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps({"n_prompts": len(rows), "metrics": output["metrics_by_k"],
                      "latency_and_failures": latency_summary,
                      "vector_index_available": vector_available,
                      "vector_initialization_seconds": output["vector_initialization_seconds"]}, indent=2))
    print(f"Detailed results written to {args.output}")


if __name__ == "__main__":
    main()
