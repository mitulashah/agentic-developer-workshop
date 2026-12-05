"""Summarize synthetic evaluation results. No network or deployment actions."""

import argparse
import json
import sys
from pathlib import Path


def load_run(path):
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or set(payload) != {"cases"}:
        raise ValueError("A run must be an object containing only 'cases'.")
    cases = payload["cases"]
    if not isinstance(cases, list) or not cases:
        raise ValueError("'cases' must be a non-empty list.")
    seen = set()
    for case in cases:
        if not isinstance(case, dict) or set(case) != {"id", "passed", "latency_ms"}:
            raise ValueError("Each case needs only id, passed and latency_ms.")
        name = case["id"]
        if not isinstance(name, str) or not name.strip() or name in seen:
            raise ValueError("Case IDs must be non-empty, unique strings.")
        if type(case["passed"]) is not bool:
            raise ValueError("'passed' must be a JSON boolean.")
        if type(case["latency_ms"]) is not int or case["latency_ms"] < 0:
            raise ValueError("'latency_ms' must be a non-negative integer.")
        seen.add(name)
    return cases


def summarize(cases):
    return {
        "total": len(cases),
        "passed": sum(case["passed"] for case in cases),
        "failed": sorted(case["id"] for case in cases if not case["passed"]),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", help="Path to one evaluation-results JSON file.")
    args = parser.parse_args(argv)
    try:
        result = summarize(load_run(args.run))
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as error:
        print(f"Input error: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 1 if result["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
