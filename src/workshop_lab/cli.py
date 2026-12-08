import argparse
import asyncio
import importlib.metadata
import json
import sqlite3
import sys
import time
from contextlib import closing
from dataclasses import asdict
from pathlib import Path

from pydantic import ValidationError

from . import __version__
from .domain import PositionBook, parse_delivery_quantity
from .engine import Lab
from .knowledge import Knowledge, public_document
from .live import LivePlanner, LiveSettings
from .models import DEMO_IDENTITIES, ConfigurationError, LabError, Request, demo_principal
from .store import Store
from .telemetry import Telemetry


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        description="Trading Analytics & Research lab; legacy position commands remain available."
    )
    commands = root.add_subparsers(dest="command", required=True)
    commands.add_parser(
        "research", help="Read-only research agent, sources, PDFs, UI and evaluations."
    )
    commands.add_parser("contracts", help="Contract comparison app, extractors and evaluations.")
    commands.add_parser("finance", help="Finance analysis app, sources and evaluations.")
    for name in (
        "run",
        "position",
        "monitor",
        "search",
        "show",
        "approve",
        "reject",
        "modify",
        "execute",
        "history",
        "evaluate",
        "preflight",
        "ui",
    ):
        command = commands.add_parser(name)
        command.add_argument("--state-dir", type=Path, default=Path("artifacts"))
        if name not in {"evaluate", "preflight", "ui"}:
            command.add_argument(
                "--user",
                choices=sorted(DEMO_IDENTITIES),
                default="trader" if name in {"approve", "reject"} else "scheduler",
                help="Demo persona, NOT authenticated identity.",
            )
        if name in {"run", "history", "monitor"}:
            command.add_argument("--session", default="demo" if name != "monitor" else "monitor")
        if name in {"run", "search"}:
            command.add_argument("question")
        if name in {"run", "position", "monitor", "search", "approve", "modify", "execute", "ui"}:
            command.add_argument(
                "--book", type=Path, help="Synthetic source-feed JSON; never production data."
            )
        if name == "position":
            command.add_argument("position_id")
        if name == "run":
            command.add_argument(
                "--fault",
                choices=("none", "search_timeout", "reconcile_timeout"),
                default="none",
            )
        if name in {"show", "approve", "reject", "modify", "execute"}:
            command.add_argument("draft_id")
        if name in {"approve", "reject", "modify"}:
            command.add_argument("--fingerprint", required=True)
        if name == "reject":
            command.add_argument("--reason", required=True)
        if name == "modify":
            command.add_argument("--delivery-quantity", required=True)
        if name in {"execute", "approve"}:
            command.add_argument("--fault", choices=("none", "lost_response"), default="none")
        if name == "monitor":
            command.add_argument("--interval", type=float, default=10)
            command.add_argument("--cycles", type=int)
        if name == "evaluate":
            command.add_argument("--out", type=Path, default=Path("artifacts") / "evaluation.json")
        if name == "ui":
            command.add_argument("--port", type=int, default=8501)
    return root


def preflight() -> dict[str, str | bool]:
    LiveSettings.from_environment()
    return {
        "python": sys.version.split()[0],
        "lab_version": __version__,
        "scenario": "supply-trading-position-exceptions",
        "agent_framework_core": importlib.metadata.version("agent-framework-core"),
        "agent_framework_openai": importlib.metadata.version("agent-framework-openai"),
        "endpoint_configured": True,
        "mode": "live",
        "network_call": False,
        "cloud_access_verified": False,
        "operational_systems": "synthetic local feeds only",
        "identity": "demo personas, not authenticated users",
    }


def perform(args: argparse.Namespace) -> tuple[dict[str, object] | list[object], int]:
    if args.command == "preflight":
        return dict(preflight()), 0
    if args.command == "evaluate":
        from .evaluation import evaluate

        result = evaluate(args.out, args.state_dir)
        return result, 0 if result["passed"] == result["total"] else 1
    principal = demo_principal(args.user)
    with (
        closing(Telemetry(args.state_dir / "traces.jsonl")) as telemetry,
        closing(Store(args.state_dir / "position.sqlite")) as store,
    ):
        if args.command == "show":
            return asdict(store.show_draft(args.draft_id, principal)), 0
        if args.command == "reject":
            return asdict(store.reject(args.draft_id, args.fingerprint, principal, args.reason)), 0
        if args.command == "history":
            return list(store.history(principal, args.session)), 0
        knowledge = Knowledge(PositionBook.load(getattr(args, "book", None)))
        lab = Lab(store, telemetry, knowledge)
        if args.command == "position":
            return {
                "simulation": store.demo_now(knowledge.book.data.simulated_start).isoformat(),
                "sources": lab.snapshot(args.position_id, principal).model_dump(mode="json"),
                "assessment": asdict(lab.assess(args.position_id, principal)),
            }, 0
        if args.command in {"run", "monitor"}:
            lab.planner = LivePlanner(LiveSettings.from_environment())
            if args.command == "monitor":
                changes = asyncio.run(lab.poll(principal, args.session))
                return {
                    "simulation": store.demo_now(knowledge.book.data.simulated_start).isoformat(),
                    "changes": [asdict(item) for item in changes],
                    "submission_count": store.submission_count(),
                }, 0
            result = asyncio.run(
                lab.run(
                    Request(
                        principal,
                        args.session,
                        args.question,
                        fault=args.fault,
                    )
                )
            )
            return asdict(result), 2 if result.error is not None else 0
        if args.command == "search":
            return {
                "sources": [
                    public_document(item) for item in knowledge.search(args.question, principal)
                ]
            }, 0
        if args.command == "approve":
            return asdict(
                lab.authorize_and_submit(
                    args.draft_id,
                    args.fingerprint,
                    principal,
                    simulate_lost_response=args.fault == "lost_response",
                )
            ), 0
        if args.command == "modify":
            return asdict(
                lab.modify(
                    args.draft_id,
                    args.fingerprint,
                    principal,
                    parse_delivery_quantity(args.delivery_quantity),
                )
            ), 0
        if args.command == "execute":
            return asdict(
                lab.execute(
                    args.draft_id,
                    principal,
                    simulate_lost_response=args.fault == "lost_response",
                )
            ), 0
        raise ValueError("Unknown command.")


def main(argv: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if argv is None else argv
    if arguments and arguments[0] == "research":
        from .research.cli import main as research_main

        return research_main(arguments[1:])
    if arguments and arguments[0] == "contracts":
        from .contracts.cli import main as contracts_main

        return contracts_main(arguments[1:])
    if arguments and arguments[0] == "finance":
        from .finance.cli import main as finance_main

        return finance_main(arguments[1:])
    args = parser().parse_args(argv)
    try:
        if args.command == "ui":
            if not 1 <= args.port <= 65535:
                raise ValueError("Choose a TCP port between 1 and 65535.")
            try:
                importlib.metadata.version("streamlit")
            except importlib.metadata.PackageNotFoundError as error:
                raise ConfigurationError(
                    'Install the UI extra: python -m pip install -c requirements.lock -e ".[ui]".'
                ) from error
            from .ui import launch

            return launch(args.state_dir, args.port, args.book)
        if args.command == "monitor":
            if args.interval < 0 or not (args.interval < float("inf")):
                raise ValueError("The monitoring interval must be finite and nonnegative.")
            if args.cycles is not None and args.cycles < 1:
                raise ValueError("Use a positive cycle count.")
            if args.interval == 0 and args.cycles is None:
                raise ValueError(
                    "Monitoring without a cycle limit requires a positive polling interval."
                )
            cycle = 0
            while args.cycles is None or cycle < args.cycles:
                output, code = perform(args)
                print(json.dumps(output, sort_keys=True), flush=True)
                if code:
                    return code
                cycle += 1
                if args.cycles is None or cycle < args.cycles:
                    time.sleep(args.interval)
            return 0
        output, code = perform(args)
    except KeyboardInterrupt:
        return 0
    except (
        LabError,
        ValueError,
        ValidationError,
        OSError,
        sqlite3.Error,
        importlib.metadata.PackageNotFoundError,
    ) as error:
        print(
            json.dumps(
                {
                    "error": error.code
                    if isinstance(error, LabError)
                    else "INPUT_OR_ENVIRONMENT_ERROR",
                    "message": str(error),
                },
                sort_keys=True,
            ),
            file=sys.stderr,
        )
        return 2
    print(json.dumps(output, sort_keys=True))
    return code
