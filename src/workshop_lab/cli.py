import argparse
import asyncio
import importlib.metadata
import json
import sqlite3
import sys
from contextlib import closing
from dataclasses import asdict
from pathlib import Path

from pydantic import ValidationError

from . import __version__
from .domain import CargoBook
from .engine import Lab
from .knowledge import Knowledge, public_document
from .live import LivePlanner, LiveSettings
from .models import DEMO_IDENTITIES, ConfigurationError, LabError, Request, demo_principal
from .store import Store
from .telemetry import Telemetry


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        description="Synthetic oil-and-gas Supply & Trading cargo review."
    )
    commands = root.add_subparsers(dest="command", required=True)
    for name in (
        "run",
        "cargo",
        "search",
        "show",
        "approve",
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
                default="reviewer" if name == "approve" else "trader",
                help="Synthetic identity selection, NOT real authentication.",
            )
        if name in {"run", "history"}:
            command.add_argument("--session", default="demo")
        if name in {"run", "search"}:
            command.add_argument("question")
        if name in {"run", "cargo", "execute", "search"}:
            command.add_argument("--book", type=Path, help="Approved synthetic trading-book JSON.")
        if name == "cargo":
            command.add_argument("cargo_id")
        if name == "run":
            command.add_argument(
                "--fault", choices=("none", "search_timeout", "reconcile_timeout"), default="none"
            )
        if name in {"show", "approve", "execute"}:
            command.add_argument("draft_id")
        if name == "approve":
            command.add_argument("--fingerprint", required=True)
        if name == "execute":
            command.add_argument("--fault", choices=("none", "lost_response"), default="none")
        if name == "evaluate":
            command.add_argument("--out", type=Path, default=Path("artifacts") / "evaluation.json")
        if name == "ui":
            command.add_argument("--port", type=int, default=8501)
    return root


def preflight() -> dict[str, str | bool]:
    LiveSettings.from_environment()
    result: dict[str, str | bool] = {
        "python": sys.version.split()[0],
        "lab_version": __version__,
        "scenario": "oil-and-gas-supply-trading",
        "agent_framework_core": importlib.metadata.version("agent-framework-core"),
        "mode": "live",
        "agent_framework_openai": importlib.metadata.version("agent-framework-openai"),
        "endpoint_configured": True,
        "cloud_access_verified": False,
        "network_call": False,
        "identity": "synthetic demo identities, not Entra end-user authentication",
    }
    return result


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
        closing(Store(args.state_dir / "supply-trading.sqlite")) as store,
    ):
        if args.command == "show":
            return asdict(store.show_draft(args.draft_id, principal)), 0
        if args.command == "approve":
            with telemetry.tracer.start_as_current_span(
                "application.approve", record_exception=False
            ):
                return asdict(store.approve(args.draft_id, args.fingerprint, principal)), 0
        if args.command == "history":
            return list(store.history(principal, args.session)), 0
        knowledge = Knowledge(book=CargoBook.load(getattr(args, "book", None)))
        if args.command == "cargo":
            nomination = knowledge.book.nomination(args.cargo_id, principal)
            contract = knowledge.book.contract(nomination.contract_id, principal)
            return {
                "nomination": nomination.model_dump(mode="json"),
                "contract": contract.model_dump(mode="json"),
                "assessment": asdict(knowledge.book.assess(args.cargo_id, principal)),
            }, 0
        if args.command == "run":
            planner = LivePlanner(LiveSettings.from_environment())
            request = Request(principal, args.session, args.question, fault=args.fault)
            result = asyncio.run(Lab(store, telemetry, knowledge, planner=planner).run(request))
            return asdict(result), 2 if result.error is not None else 0
        if args.command == "search":
            documents = knowledge.search(args.question, principal)
            return {"sources": [public_document(document) for document in documents]}, 0
        if args.command == "execute":
            return asdict(
                Lab(store, telemetry, knowledge).execute(
                    args.draft_id, principal, simulate_lost_response=args.fault == "lost_response"
                )
            ), 0
        raise ValueError("Unknown command.")


def main(argv: list[str] | None = None) -> int:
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

            return launch(args.state_dir, args.port)
        output, code = perform(args)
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
