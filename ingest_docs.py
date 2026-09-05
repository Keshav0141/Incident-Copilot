"""Ingest markdown runbooks into a persisted Chroma vectorstore.

Chunks per heading, with metadata: filepath, heading, start_line.
Stored at ./chroma_runbooks/, collection 'runbooks', deduped via upsert.
"""

import hashlib
import re
from pathlib import Path

RUNBOOKS_DIR = Path(__file__).resolve().parent / "seed_data" / "runbooks"
CHROMA_DIR = Path(__file__).resolve().parent / "chroma_runbooks"
COLLECTION_NAME = "runbooks"

HEADING_RE = re.compile(r"^(#{1,6})\s+(.+)$")


def _parse_markdown(path: Path):
    """Split a markdown file into per-heading chunks."""
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    chunks = []
    current_heading = path.stem
    current_start = 1
    current_body_lines = []
    heading_text = current_heading

    def flush():
        body = "\n".join(current_body_lines).strip()
        if body:
            doc = f"# {heading_text}\n\n{body}" if heading_text != path.stem else body
            chunks.append(
                {
                    "heading": heading_text,
                    "start_line": current_start,
                    "text": doc,
                }
            )

    for idx, line in enumerate(lines, start=1):
        m = HEADING_RE.match(line)
        if m:
            flush()
            heading_text = m.group(2).strip()
            current_heading = heading_text
            current_start = idx
            current_body_lines = []
        else:
            current_body_lines.append(line)

    flush()
    return chunks


def ingest(force: bool = False):
    try:
        import chromadb
        from chromadb.utils import embedding_functions
    except ImportError as exc:
        raise SystemExit(f"Missing dependency: {exc}. Run pip install -r requirements.txt") from exc

    if not RUNBOOKS_DIR.exists():
        raise SystemExit(f"Runbooks dir not found: {RUNBOOKS_DIR}")

    md_files = sorted(RUNBOOKS_DIR.glob("*.md"))
    if not md_files:
        raise SystemExit(f"No markdown files in {RUNBOOKS_DIR}")

    ef = embedding_functions.SentenceTransformerEmbeddingFunction(
        model_name="sentence-transformers/all-MiniLM-L6-v2"
    )
    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    collection = client.get_or_create_collection(
        name=COLLECTION_NAME,
        embedding_function=ef,
        metadata={"hnsw:space": "cosine"},
    )

    all_ids, all_docs, all_metas = [], [], []
    for md in md_files:
        rel = md.name
        chunks = _parse_markdown(md)
        for chunk in chunks:
            raw_id = f"{rel}#{chunk['heading']}:{chunk['start_line']}"
            cid = hashlib.md5(raw_id.encode()).hexdigest()[:16] + ":" + raw_id
            # sanitize id (Chroma ids must be unique strings, no strict charset limit)
            cid = re.sub(r"[^a-zA-Z0-9._-]", "_", cid)
            all_ids.append(cid)
            all_docs.append(chunk["text"])
            all_metas.append(
                {
                    "filepath": rel,
                    "heading": chunk["heading"],
                    "start_line": chunk["start_line"],
                }
            )

    if not all_ids:
        print("No chunks to ingest.")
        return

    # upsert handles dedupe on re-ingest
    collection.upsert(ids=all_ids, documents=all_docs, metadatas=all_metas)
    count = collection.count()
    print(f"Ingested {len(all_ids)} chunk(s) from {len(md_files)} file(s) into {CHROMA_DIR} (total in collection: {count}).")
    for md in md_files:
        print(f"  - {md.name}")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Ingest runbook markdown into Chroma")
    parser.add_argument("--force", action="store_true", help="Force re-ingest (upsert is idempotent anyway)")
    args = parser.parse_args()
    ingest(force=args.force)
