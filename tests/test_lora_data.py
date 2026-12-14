import json
import tempfile
import unittest
from pathlib import Path

from ml.finetune_lora import load_jsonl, validate_group_split


class LoraDataValidationTests(unittest.TestCase):
    def test_rejects_train_validation_incident_group_overlap(self):
        with self.assertRaises(ValueError):
            validate_group_split([{"group": "incident-1"}], [{"group": "incident-1"}])

    def test_accepts_disjoint_incident_groups(self):
        validate_group_split([{"group": "incident-1"}], [{"group": "incident-2"}])

    def test_jsonl_requires_group_field(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "data.jsonl"
            path.write_text(json.dumps({"text": "database timeout", "label": "database"}) + "\n")
            with self.assertRaises(ValueError):
                load_jsonl(str(path))


if __name__ == "__main__":
    unittest.main()
