"""Aggregate latency, token and outcome statistics from live result files.

Usage: python evaluation/summarize_results.py evaluation/results/*-live-*.json
The first request in each results file ran in a fresh process and is reported
as "cold"; requests that waited on a provider rate limit are reported apart.
"""

import json
import statistics
import sys
from pathlib import Path


def stats(values):
    values = [v for v in values if v is not None]
    if not values:
        return None
    ordered = sorted(values)
    out = {"n": len(values), "mean": round(statistics.mean(values), 1),
           "median": round(statistics.median(values), 1),
           "min": round(ordered[0], 1), "max": round(ordered[-1], 1)}
    if len(values) >= 20:
        out["p95"] = round(ordered[int(0.95 * (len(ordered) - 1))], 1)
    return out


def main(paths):
    runs = []
    for path in paths:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        for index, run in enumerate(data["runs"]):
            run["_file"] = Path(path).name
            run["_cold"] = index == 0 or (run.get("concurrency", 1) > 1 and run.get("batch") == 1)
            runs.append(run)
    ok = [r for r in runs if r["http_status"] == 200]
    waited = [r for r in ok if r["metrics"]["provider_retries"]]
    clean = [r for r in ok if not r["metrics"]["provider_retries"]]
    calls = {"planner": [], "verifier": [], "report": []}
    for r in clean:
        for node in calls:
            calls[node].extend(r["metrics"]["node_ms"].get(node, []))
    retrieval = {}
    for r in ok:
        for source, values in r["metrics"]["retrieval_ms"].items():
            retrieval.setdefault(source, []).extend(values)
    summary = {
        "requests": len(runs),
        "http_200": len(ok),
        "http_errors": sorted({(r["http_status"], json.dumps(r.get("error"))) for r in runs if r["http_status"] != 200}),
        "end_to_end_ms_warm_no_rate_limit_wait": stats([r["wall_ms"] for r in clean if not r["_cold"]]),
        "end_to_end_ms_cold_no_rate_limit_wait": stats([r["wall_ms"] for r in clean if r["_cold"]]),
        "end_to_end_ms_with_rate_limit_wait": stats([r["wall_ms"] for r in waited]),
        "node_ms_no_rate_limit_wait": {k: stats(v) for k, v in calls.items()},
        "retrieval_ms": {k: stats(v) for k, v in retrieval.items()},
        "llm_calls_per_request": stats([r["llm_calls_reported"] for r in ok]),
        "tokens_per_request": stats([r["metrics"]["llm_total_tokens"] for r in ok]),
        "retry_count": stats([r["retry_count"] for r in ok]),
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main(sys.argv[1:])
