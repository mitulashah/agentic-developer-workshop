from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
from pathlib import Path

from dotenv import load_dotenv

from .models import FinanceError
from .sources import SOURCES, get_source

DEFAULT_STATE = Path("artifacts") / "finance"
REVIEWERS = ("rules", "foundry")


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        prog="workshop-finance", description="Analyze finance data with cited calculations."
    )
    commands = root.add_subparsers(dest="command", required=True)

    def source_options(command: argparse.ArgumentParser) -> None:
        command.add_argument("--source", choices=SOURCES)
        command.add_argument("--workbook", type=Path, help="Excel workbook for the excel source.")

    source_options(commands.add_parser("load", help="Load facts and data issues from a source."))

    analyze = commands.add_parser("analyze", help="Calculate figures for one analysis.")
    analyze.add_argument("analysis", choices=("summary", "variance", "trend"))
    analyze.add_argument("--period", default="2026-Q2")
    analyze.add_argument("--scenario", choices=("Actual", "Budget"), default="Actual")
    analyze.add_argument("--segment", default="Gas Trading")
    analyze.add_argument(
        "--metric",
        default="revenue",
        choices=("revenue", "cogs", "gross_profit", "opex", "operating_income"),
    )
    analyze.add_argument("--reviewer", choices=REVIEWERS, default="rules")
    analyze.add_argument("--out", type=Path)
    source_options(analyze)

    context = commands.add_parser("context", help="Retrieve passages from the knowledge base.")
    context.add_argument("query")

    evaluate = commands.add_parser("evaluate", help="Run the local evaluation cases.")
    evaluate.add_argument("--reviewer", choices=REVIEWERS, default="rules")
    evaluate.add_argument("--out", type=Path, default=DEFAULT_STATE / "evaluation.json")

    commands.add_parser("agent-create", help="Create a version of the Foundry prompt agent.")

    samples = commands.add_parser("sample-workbooks", help="Write the sample workbooks.")
    samples.add_argument("--out", type=Path, default=DEFAULT_STATE / "samples")

    ui = commands.add_parser("ui", help="Open the finance app.")
    ui.add_argument("--port", type=int, default=8503)
    return root


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        return probe.connect_ex(("127.0.0.1", port)) != 0


def _reviewer(name: str):
    if name == "foundry":
        from .agent import review_with_agent

        return review_with_agent
    from .agent import review_with_rules

    return review_with_rules


def run(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if args.command == "load":
        result = get_source(args.source, args.workbook).load().model_dump(mode="json")
    elif args.command == "analyze":
        from .evaluation import run_analysis

        dataset = get_source(args.source, args.workbook).load()
        parameters = {
            "period": args.period,
            "scenario": args.scenario,
            "segment": args.segment,
            "metric": args.metric,
        }
        analysis = _reviewer(args.reviewer)(run_analysis(dataset, args.analysis, parameters))
        result = analysis.model_dump(mode="json")
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    elif args.command == "context":
        from .sources import FoundryIQContext

        passages = FoundryIQContext().retrieve(args.query)
        result = {"passages": [p.model_dump() for p in passages]}
    elif args.command == "evaluate":
        from .evaluation import evaluate

        review = _reviewer(args.reviewer) if args.reviewer == "foundry" else None
        result = evaluate(review, args.out)
        print(json.dumps(result, indent=2))
        return 0 if result["passed"] else 1
    elif args.command == "agent-create":
        from .agent import create_agent

        result = create_agent()
    elif args.command == "sample-workbooks":
        from .samples import write_sample_workbooks

        result = {"written": [str(p) for p in write_sample_workbooks(args.out)]}
    else:
        if not 1 <= args.port <= 65535:
            raise FinanceError("--port must be 1-65535.")
        if not _port_free(args.port):
            raise FinanceError(f"Port {args.port} is in use. Pass --port with a free port.")
        return subprocess.call(
            [
                sys.executable,
                "-m",
                "streamlit",
                "run",
                str(Path(__file__).with_name("ui.py")),
                "--server.address=127.0.0.1",
                f"--server.port={args.port}",
                "--server.headless=true",
                "--browser.gatherUsageStats=false",
            ],
            env=dict(os.environ),
        )
    print(json.dumps(result, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    try:
        return run(argv)
    except FinanceError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
