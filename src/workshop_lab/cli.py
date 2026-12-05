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

from .engine import Lab, OfflinePlanner
from .knowledge import Knowledge, public_document
from .live import LivePlanner, LiveSettings
from .models import DEMO_IDENTITIES, ConfigurationError, LabError, Request, demo_principal
from .store import Store
from .telemetry import Telemetry


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description="Synthetic service-request agent workshop.")
    commands = root.add_subparsers(dest="command", required=True)
    for name in ("run", "search", "show", "approve", "execute", "history", "evaluate", "preflight"):
        command = commands.add_parser(name)
        command.add_argument("--state-dir", type=Path, default=Path("artifacts"))
        if name not in {"evaluate", "preflight"}:
            command.add_argument(
                "--user",
                choices=sorted(DEMO_IDENTITIES),
                default="bob" if name == "approve" else "alice",
                help="Synthetic identity selection, NOT real authentication.",
            )
        if name in {"run", "history"}:
            command.add_argument("--session", default="demo")
        if name in {"run", "preflight"}:
            command.add_argument("--mode", choices=("offline", "live"), default="offline")
        if name in {"run", "search"}:
            command.add_argument("question")
        if name == "run":
            command.add_argument("--fault", choices=("none", "search_timeout"), default="none")
        if name in {"show", "approve", "execute"}:
            command.add_argument("draft_id")
        if name == "approve":
            command.add_argument("--fingerprint", required=True)
        if name == "execute":
            command.add_argument("--fault", choices=("none", "lost_response"), default="none")
        if name == "evaluate":
            command.add_argument("--out", type=Path, default=Path("artifacts/evaluation.json"))
    return root


def preflight(mode: str) -> dict[str, str | bool]:
    result: dict[str, str | bool] = {
        "python": sys.version.split()[0],
        "agent_framework_core": importlib.metadata.version("agent-framework-core"),
        "mode": mode,
        "network_call": False,
        "identity": "synthetic demo identities, not Entra end-user authentication",
    }
    if mode == "live":
        LiveSettings.from_environment()
        try:
            result["agent_framework_foundry"] = importlib.metadata.version(
                "agent-framework-foundry"
            )
        except importlib.metadata.PackageNotFoundError as error:
            raise ConfigurationError(
                "Install the live extra: python -m pip install -e '.[live]'."
            ) from error
        result["cloud_access_verified"] = False
    return result


def perform(args: argparse.Namespace) -> tuple[dict[str, object] | list[object], int]:
    if args.command == "preflight":
        return dict(preflight(args.mode)), 0
    if args.command == "evaluate":
        from .evaluation import evaluate

        result = evaluate(args.out, args.state_dir)
        return result, 0 if result["passed"] == result["total"] else 1

    principal = demo_principal(args.user)
    with (
        closing(Telemetry(args.state_dir / "traces.jsonl")) as telemetry,
        closing(Store(args.state_dir / "lab.sqlite")) as store,
    ):
        if args.command == "run":
            planner = (
                LivePlanner(LiveSettings.from_environment())
                if args.mode == "live"
                else OfflinePlanner()
            )
            request = Request(principal, args.session, args.question, args.mode, args.fault)
            result = asyncio.run(Lab(store, telemetry, planner=planner).run(request))
            return asdict(result), 2 if result.error is not None else 0
        if args.command == "search":
            documents = Knowledge().search(args.question, principal)
            return {"sources": [public_document(document) for document in documents]}, 0
        if args.command == "show":
            return asdict(store.show_draft(args.draft_id, principal)), 0
        if args.command == "approve":
            with telemetry.tracer.start_as_current_span(
                "application.approve", record_exception=False
            ):
                return asdict(store.approve(args.draft_id, args.fingerprint, principal)), 0
        if args.command == "execute":
            with telemetry.tracer.start_as_current_span(
                "application.execute", record_exception=False
            ):
                return asdict(
                    store.execute(
                        args.draft_id,
                        principal,
                        simulate_lost_response=args.fault == "lost_response",
                    )
                ), 0
        if args.command == "history":
            return list(store.history(principal, args.session)), 0
        raise ValueError("Unknown command.")


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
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
