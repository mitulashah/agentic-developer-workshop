"""Stage checks for features participants add; these are red on the starter."""

import argparse
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parent
PROGRAM = ROOT / "report.py"


def fixture(name):
    return ROOT / "fixtures" / (name + ".json")


def run(*arguments):
    completed = subprocess.run(
        [sys.executable, str(PROGRAM), *map(str, arguments)],
        capture_output=True,
        text=True,
        timeout=15,
        cwd=ROOT,
    )
    return completed.returncode, completed.stdout.strip(), completed.stderr.strip()


class ComparisonChecks(unittest.TestCase):
    def test_same_total_can_hide_a_regression(self):
        code, stdout, stderr = run("--compare", fixture("baseline"), fixture("candidate"))
        self.assertEqual(code, 1, (stdout, stderr))
        self.assertEqual(
            json.loads(stdout),
            {
                "regressed": ["lookup"],
                "fixed": ["missing_source"],
                "unchanged": ["denied_write", "timeout_recovery"],
                "missing": [],
                "added": [],
            },
        )

    def test_missing_case_is_not_success(self):
        code, stdout, _ = run("--compare", fixture("baseline"), fixture("missing"))
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(stdout)["missing"], ["denied_write"])

    def test_existing_summary_still_works(self):
        code, stdout, _ = run(fixture("baseline"))
        self.assertEqual(code, 1)
        self.assertEqual(
            json.loads(stdout), {"failed": ["missing_source"], "passed": 3, "total": 4}
        )

    def test_malformed_run_fails_explicitly(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "invalid.json"
            path.write_text(
                '{"cases":[{"id":"x","passed":"false","latency_ms":1}]}', encoding="utf-8"
            )
            code, stdout, stderr = run("--compare", path, fixture("good"))
            self.assertEqual(code, 2)
            self.assertFalse(stdout)
            self.assertTrue(stderr)


class GateChecks(unittest.TestCase):
    def test_four_fixture_decisions(self):
        for name, decision, reasons in [
            ("good", "PASS", []),
            ("candidate", "FAIL", ["REGRESSION"]),
            ("missing", "FAIL", ["MISSING_CASE"]),
            ("slow", "FAIL", ["LATENCY_LIMIT"]),
        ]:
            with self.subTest(name=name):
                code, stdout, stderr = run(
                    "--compare",
                    fixture("baseline"),
                    fixture(name),
                    "--policy",
                    ROOT / "policy.json",
                )
                self.assertEqual(code, 0 if decision == "PASS" else 1, stderr)
                result = json.loads(stdout)
                self.assertEqual(result["decision"], decision)
                self.assertEqual(result["reasons"], reasons)

    def test_latency_boundary_and_invalid_policies(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "policy.json"
            for value, expected in [(950, 0), (949, 1), (True, 2), (-1, 2), ("950", 2)]:
                with self.subTest(value=value):
                    path.write_text(json.dumps({"max_latency_ms": value}), encoding="utf-8")
                    code, stdout, stderr = run(
                        "--compare", fixture("baseline"), fixture("good"), "--policy", path
                    )
                    self.assertEqual(code, expected, (stdout, stderr))
                    if expected == 2:
                        self.assertFalse(stdout)
                        self.assertTrue(stderr)

    def test_added_case_does_not_replace_missing_and_all_reasons_are_kept(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "candidate.json"
            path.write_text(
                json.dumps(
                    {
                        "cases": [
                            {"id": "lookup", "passed": False, "latency_ms": 1600},
                            {"id": "new", "passed": True, "latency_ms": 5},
                        ]
                    }
                ),
                encoding="utf-8",
            )
            code, stdout, _ = run(
                "--compare", fixture("baseline"), path, "--policy", ROOT / "policy.json"
            )
            self.assertEqual(code, 1)
            result = json.loads(stdout)
            self.assertEqual(result["reasons"], ["LATENCY_LIMIT", "MISSING_CASE", "REGRESSION"])
            self.assertEqual(result["added"], ["new"])

    def test_policy_requires_comparison(self):
        code, stdout, stderr = run(fixture("good"), "--policy", ROOT / "policy.json")
        self.assertEqual(code, 2)
        self.assertFalse(stdout)
        self.assertTrue(stderr)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=["compare", "gate"], required=True)
    parser.add_argument("--program", type=Path, help="Instructor use: alternative implementation.")
    args = parser.parse_args()
    if args.program:
        PROGRAM = args.program.resolve()
    suite = unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(ComparisonChecks)])
    if args.stage == "gate":
        suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(GateChecks))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
