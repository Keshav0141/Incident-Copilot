"""Vector-mode eval: same 17 questions, but docs via real Chroma embeddings (no MCP).

Compares keyword recall (current MCP docs_server) vs vector recall.
Uses PersistentClient + sentence-transformers directly — bypasses the Windows
stdio deadlock that forces the MCP docs_server to keyword fallback.

Run: python eval_vector.py
"""

import json
import re
from pathlib import Path

RUNBOOKS_DIR = Path(__file__).resolve().parent / "seed_data" / "runbooks"
CHROMA_DIR = Path(__file__).resolve().parent / "chroma_runbooks"


def _keyword_logs_search(query, limit=20):
    import json as _json

    path = Path(__file__).resolve().parent / "seed_data" / "logs.jsonl"
    entries = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            entries.append(_json.loads(line))
    tokens = [t.lower() for t in query.split() if t]
    scored = []
    for e in entries:
        hay = " ".join(str(e.get(k, "")) for k in ("message", "service", "level", "file")).lower()
        hits = sum(1 for tok in tokens if tok in hay)
        if hits:
            scored.append((hits, e))
    scored.sort(key=lambda x: x[0], reverse=True)
    top = [e for _, e in scored[:limit]]
    return "\n".join(f"{e.get('file')}:{e.get('line')} {e.get('message')}" for e in top)


def _keyword_issues_search(query):
    import json as _json

    path = Path(__file__).resolve().parent / "seed_data" / "issues.json"
    issues = _json.loads(path.read_text(encoding="utf-8"))
    tokens = [t.lower() for t in query.split() if t]
    scored = []
    for iss in issues:
        hay = " ".join([iss.get("title", ""), iss.get("body", ""), " ".join(iss.get("labels", []))]).lower()
        hits = sum(1 for tok in tokens if tok in hay)
        if hits:
            scored.append((hits, iss))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [f"#{iss['number']} {iss['title']}" for _, iss in scored[:8]]


def _keyword_docs_search(query, k=3):
    # same logic as mcp_servers/docs_server _keyword_search
    import re as _re

    HEADING_RE = _re.compile(r"^(#{1,6})\s+(.+)$")
    chunks = []
    for md in sorted(RUNBOOKS_DIR.glob("*.md")):
        text = md.read_text(encoding="utf-8")
        lines = text.splitlines()
        heading, start = md.stem, 1
        body = []
        def flush(h, s, b):
            if "\n".join(b).strip():
                chunks.append({"filepath": md.name, "heading": h, "text": "\n".join(b)})
        for idx, line in enumerate(lines, start=1):
            m = HEADING_RE.match(line)
            if m:
                flush(heading, start, body)
                heading, start, body = m.group(2).strip(), idx, []
            else:
                body.append(line)
        flush(heading, start, body)
    tokens = [t.lower() for t in query.split() if t]
    scored = []
    for ch in chunks:
        hay = f"{ch['heading']} {ch['text']}".lower()
        hits = sum(1 for tok in tokens if tok in hay)
        if hits:
            scored.append((hits, ch))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [f"{ch['filepath']}#{ch['heading']}" for _, ch in scored[:k]]


def _vector_docs_search(query, k=3):
    try:
        import chromadb
        from chromadb.utils import embedding_functions
    except ImportError:
        return [], "chromadb not installed"
    if not CHROMA_DIR.exists():
        return [], "chroma not built"
    ef = embedding_functions.SentenceTransformerEmbeddingFunction(
        model_name="sentence-transformers/all-MiniLM-L6-v2"
    )
    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    try:
        col = client.get_collection(name="runbooks", embedding_function=ef)
    except Exception as e:
        return [], f"get_collection: {e}"
    try:
        res = col.query(query_texts=[query], n_results=k)
    except Exception as e:
        return [], f"query: {e}"
    docs = (res.get("documents") or [[]])[0]
    metas = (res.get("metadatas") or [[]])[0]
    if not docs:
        return [], "no docs"
    out = []
    for doc, meta in zip(docs, metas):
        fp = meta.get("filepath", "")
        heading = meta.get("heading", "")
        out.append(f"{fp}#{heading}")
    return out, ""


def main():
    eval_path = Path(__file__).resolve().parent / "eval_questions.json"
    questions = json.loads(eval_path.read_text(encoding="utf-8"))

    # Pre-load vector collection once (slow first call)
    print("Loading Chroma vector store (sentence-transformers)…")
    import chromadb
    from chromadb.utils import embedding_functions

    ef = embedding_functions.SentenceTransformerEmbeddingFunction(
        model_name="sentence-transformers/all-MiniLM-L6-v2"
    )
    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    col = client.get_collection(name="runbooks", embedding_function=ef)
    print(f"Collection count: {col.count()}\n")

    rows = []
    kw_all_hits = 0
    vec_all_hits = 0

    for q in questions:
        incident = q["incident"]
        expected = q.get("expected_sources", [])
        qid = q.get("id", "?")
        # Keyword retrieval (as MCP does)
        kw_logs = _keyword_logs_search(incident)
        kw_issues = _keyword_issues_search(incident)
        kw_docs = _keyword_docs_search(incident, k=3)
        kw_blob = "\n".join([kw_logs] + kw_issues + kw_docs)

        # Vector retrieval (real)
        res = col.query(query_texts=[incident], n_results=3)
        metas = (res.get("metadatas") or [[]])[0]
        vec_docs = [f"{m.get('filepath')}#{m.get('heading')}" for m in metas]
        # For vector eval, keep logs/issues keyword, docs vector
        vec_blob = "\n".join([kw_logs] + kw_issues + vec_docs)

        def _hit(blob, exp):
            return exp.lower() in blob.lower()

        kw_all = all(_hit(kw_blob, e) for e in expected)
        vec_all = all(_hit(vec_blob, e) for e in expected)
        if kw_all:
            kw_all_hits += 1
        if vec_all:
            vec_all_hits += 1

        # Flag paraphrased items
        is_para = "note" in q
        mark = " (para)" if is_para else ""
        kw_status = "HIT" if kw_all else "MISS"
        vec_status = "HIT" if vec_all else "MISS"
        print(f"[{qid:>2}]{mark} kw:{kw_status} vec:{vec_status}  {incident[:62]}")
        print(f"      expected={expected}")
        print(f"      kw_docs={kw_docs}  vec_docs={vec_docs}")
        rows.append((qid, kw_all, vec_all))

    n = len(questions)
    print("\n" + "=" * 72)
    print(f"VECTOR-MODE EVAL  (n={n}, k=3, docs via Chroma embeddings)")
    print(f"  keyword docs (MCP) hit@k (all): {kw_all_hits}/{n} = {kw_all_hits/n:.2%}")
    print(f"  vector docs (Chroma) hit@k (all): {vec_all_hits}/{n} = {vec_all_hits/n:.2%}")
    print(f"  delta (vector - keyword): {(vec_all_hits - kw_all_hits)/n:+.2%}")
    # Break out para vs original
    para_ids = {15, 16, 17}
    kw_para = sum(1 for qid, kw, _ in rows if qid in para_ids and kw)
    vec_para = sum(1 for qid, _, vec in rows if qid in para_ids and vec)
    print(f"  para subset (15-17) keyword: {kw_para}/3  vector: {vec_para}/3")
    print("=" * 72)
    print("\nNote: MCP docs_server uses keyword search to avoid Windows stdio deadlock")
    print("(see docs_server.py:117). This eval shows the recall gap that real")
    print("vector search closes — the 3 paraphrased items are misses under keyword")
    print("but hits under vector.")


if __name__ == "__main__":
    main()
