"""Location of the evidence corpus served by the retrieval tools.

``INCIDENT_DATA_DIR`` points the log, issue and runbook tools at another corpus
with the same layout as ``seed_data/`` (``logs.jsonl``, ``issues.json`` and
``runbooks/*.md``). The evaluation scenarios use it to run the unchanged
production graph against controlled synthetic evidence.
"""

import os
from pathlib import Path

DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent / "seed_data"


def data_dir() -> Path:
    configured = os.getenv("INCIDENT_DATA_DIR", "").strip()
    return Path(configured).resolve() if configured else DEFAULT_DATA_DIR


def uses_default_corpus() -> bool:
    return data_dir() == DEFAULT_DATA_DIR.resolve()
