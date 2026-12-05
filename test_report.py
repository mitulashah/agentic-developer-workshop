import json
import tempfile
import unittest
from pathlib import Path

from report import load_run, summarize


class ReportTests(unittest.TestCase):
    def test_summary_lists_failures(self):
        cases = [
            {"id": "ok", "passed": True, "latency_ms": 10},
            {"id": "failed", "passed": False, "latency_ms": 20},
        ]
        self.assertEqual(summarize(cases), {"total": 2, "passed": 1, "failed": ["failed"]})

    def test_loader_rejects_duplicate_ids_and_boolean_latency(self):
        for cases in [
            [{"id": "a", "passed": True, "latency_ms": 1}] * 2,
            [{"id": "a", "passed": True, "latency_ms": True}],
        ]:
            with self.subTest(cases=cases), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "run.json"
                path.write_text(json.dumps({"cases": cases}), encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_run(path)


if __name__ == "__main__":
    unittest.main()
