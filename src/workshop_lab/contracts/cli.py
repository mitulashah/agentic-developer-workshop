from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
from pathlib import Path

from dotenv import load_dotenv

from .extraction import EXTRACTORS, extract_file, get_extractor
from .models import ContractError

DEFAULT_STATE = Path("artifacts") / "contracts"


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        prog="workshop-contracts", description="Compare terms and conditions in two contracts."
    )
    commands = root.add_subparsers(dest="command", required=True)

    extract = commands.add_parser("extract", help="Extract numbered sections from one contract.")
    extract.add_argument("path", type=Path)
    extract.add_argument("--extractor", choices=EXTRACTORS)

    compare = commands.add_parser("compare", help="Compare two contracts.")
    compare.add_argument("a", type=Path)
    compare.add_argument("b", type=Path)
    compare.add_argument("--extractor", choices=EXTRACTORS)
    compare.add_argument("--reviewer", choices=("rules", "foundry"), default="rules")
    compare.add_argument("--out", type=Path)

    evaluate = commands.add_parser("evaluate", help="Run the local evaluation cases.")
    evaluate.add_argument("--extractor", choices=EXTRACTORS)
    evaluate.add_argument("--reviewer", choices=("rules", "foundry"), default="rules")
    evaluate.add_argument("--out", type=Path, default=DEFAULT_STATE / "evaluation.json")

    commands.add_parser("agent-create", help="Create a version of the Foundry prompt agent.")

    pdfs = commands.add_parser("sample-pdfs", help="Write the sample contracts as PDFs.")
    pdfs.add_argument("--out", type=Path, default=DEFAULT_STATE / "samples")

    ui = commands.add_parser("ui", help="Open the comparison app.")
    ui.add_argument("--port", type=int, default=8502)
    return root


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        return probe.connect_ex(("127.0.0.1", port)) != 0


def run(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if args.command == "extract":
        document = extract_file(args.path, "A", get_extractor(args.extractor))
        result = document.model_dump(mode="json")
    elif args.command == "compare":
        from .compare import compare_documents

        extractor = get_extractor(args.extractor)
        report = compare_documents(
            extract_file(args.a, "A", extractor), extract_file(args.b, "B", extractor)
        )
        if args.reviewer == "foundry":
            from .agent import review_with_agent

            report = review_with_agent(report)
        result = report.model_dump(mode="json")
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    elif args.command == "evaluate":
        from .evaluation import evaluate

        review = None
        if args.reviewer == "foundry":
            from .agent import review_with_agent

            review = review_with_agent
        result = evaluate(get_extractor(args.extractor), review, args.out)
        print(json.dumps(result, indent=2))
        return 0 if result["passed"] else 1
    elif args.command == "agent-create":
        from .agent import create_agent

        result = create_agent()
    elif args.command == "sample-pdfs":
        from .evaluation import samples_dir
        from .samples import write_sample_pdfs

        result = {"written": [str(p) for p in write_sample_pdfs(samples_dir(), args.out)]}
    else:
        if not 1 <= args.port <= 65535:
            raise ContractError("--port must be 1-65535.")
        if not _port_free(args.port):
            raise ContractError(f"Port {args.port} is in use. Pass --port with a free port.")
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
    except ContractError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
