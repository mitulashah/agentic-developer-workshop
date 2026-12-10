import argparse
import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

from dotenv import load_dotenv
from pydantic import ValidationError

from workshop_lab.settings import ConfigurationError, LiveSettings

from .models import ResearchError


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description="Read-only Trading Analytics & Research lab.")
    commands = root.add_subparsers(dest="command", required=True)
    for name in (
        "status",
        "search",
        "ingest",
        "ask",
        "evaluate",
        "ui",
        "serve",
        "preflight",
        "feedback",
        "curate",
        "candidate",
        "compare",
        "promote",
        "rollback",
        "improvement-status",
        "improvement-export",
        "create-ercot-web-agent",
        "threads",
        "memory",
        "search-setup",
        "search-status",
    ):
        command = commands.add_parser(name)
        command.add_argument("--state-dir", type=Path, default=Path("artifacts") / "research")
        if name == "search":
            command.add_argument(
                "source",
                choices=("research", "snowflake", "rightangle", "weather", "financials", "ercot"),
            )
            command.add_argument("query")
            command.add_argument("--limit", type=int, default=5)
        if name == "ingest":
            command.add_argument("path", type=Path)
        if name == "ask":
            command.add_argument("question")
            command.add_argument("--thread")
            command.add_argument("--no-memory", action="store_true")
            command.add_argument("--previous-response-id", help="Continue a hosted conversation.")
        if name == "memory":
            command.add_argument("action", choices=("setup", "add", "list", "forget"))
            command.add_argument("value", nargs="?")
            command.add_argument("--all", action="store_true")
        if name == "evaluate":
            command.add_argument("--live", action="store_true")
            command.add_argument("--out", type=Path)
            command.add_argument(
                "--judge",
                choices=("none", "llm"),
                default="none",
                help="Also score live answers with azure-ai-evaluation evaluators "
                "(the evaluation extra) on the configured model.",
            )
            command.add_argument(
                "--repeat", type=int, default=1, help="Average each live case over 1-5 runs."
            )
            command.add_argument(
                "--baseline", type=Path, help="Earlier live report to compare scores against."
            )
            command.add_argument(
                "--live-data",
                action="store_true",
                help="With --live, score live-data cases against your configured sources "
                "instead of the synthetic scenarios.",
            )
        if name == "ui":
            command.add_argument("--port", type=int, default=8501)
        if name == "feedback":
            command.add_argument("trace_id")
            command.add_argument("--rating", type=int, required=True)
            command.add_argument(
                "--category",
                required=True,
                choices=(
                    "wrong_source",
                    "missing_citation",
                    "stale_data",
                    "calculation_error",
                    "other",
                ),
            )
            command.add_argument("--expected", required=True)
            command.add_argument("--notes", default="")
        if name == "curate":
            command.add_argument("feedback_id")
            command.add_argument("--expected-id", action="append", default=[])
            command.add_argument("--require", action="append", default=[])
            command.add_argument("--forbid", action="append", default=[])
            command.add_argument("--split", choices=("evaluation", "tuning"), default="evaluation")
        if name == "candidate":
            from .agent import DEFAULT_TOOL_DESCRIPTION

            command.add_argument("name")
            command.add_argument("--guidance", required=True)
            command.add_argument("--retrieval-limit", type=int, default=5)
            command.add_argument(
                "--tool-description",
                default=DEFAULT_TOOL_DESCRIPTION,
            )
        if name in {"compare", "promote"}:
            command.add_argument("candidate_id")
        if name == "promote":
            command.add_argument("--comparison", required=True)
        if name == "rollback":
            command.add_argument("version")
        if name in {"promote", "rollback"}:
            command.add_argument("--actor", required=True)
            command.add_argument("--approve", action="store_true")
        if name == "improvement-export":
            command.add_argument("--out", type=Path, required=True)
    return root


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    load_dotenv(".env", override=False)
    try:
        from .sources import SourceRegistry

        if args.command == "status":
            result = [item.model_dump() for item in SourceRegistry(args.state_dir).statuses()]
        elif args.command == "search":
            if not 1 <= args.limit <= 10:
                raise ResearchError("--limit must be 1-10.")
            result = [
                item.model_dump(mode="json")
                for item in SourceRegistry(args.state_dir).search(
                    args.source, args.query, args.limit
                )
            ]
        elif args.command == "ingest":
            result = SourceRegistry(args.state_dir).documents.ingest(args.path)
        elif args.command == "ask":
            from .hosted_client import agent_mode, ask_hosted

            if agent_mode() == "hosted":
                if args.thread or args.no_memory:
                    raise ResearchError("--thread and --no-memory apply only to local mode.")
                result = ask_hosted(args.question, args.previous_response_id)
            else:
                if args.previous_response_id:
                    raise ResearchError("--previous-response-id requires hosted mode.")
                from .conversation import ask_in_thread

                answer = asyncio.run(
                    ask_in_thread(
                        args.question,
                        args.state_dir,
                        args.thread,
                        use_memory=not args.no_memory,
                    )
                )
                result = answer.model_dump(mode="json")
                if args.thread:
                    result["thread_id"] = args.thread
        elif args.command == "threads":
            from .conversation import ThreadStore

            result = ThreadStore(args.state_dir).list()
        elif args.command == "memory":
            from .conversation import get_memory_store

            store = get_memory_store(args.state_dir)
            if args.action == "setup":
                if store.backend != "search":
                    raise ResearchError("memory setup applies only to RESEARCH_MEMORY=search.")
                result = store.setup()
            elif args.action == "add":
                result = store.add(args.value or "")
            elif args.action == "list":
                result = {"backend": store.backend, "memories": store.list()}
            else:
                if bool(args.value) == args.all:
                    raise ResearchError("memory forget needs a memory ID or --all.")
                result = {"backend": store.backend, "forgotten": store.forget(args.value)}
        elif args.command == "search-setup":
            from .azure_search import ResearchSearch

            result = ResearchSearch.from_environment().setup()
        elif args.command == "search-status":
            from .azure_search import ResearchSearch

            result = ResearchSearch.from_environment().indexer_status()
        elif args.command == "evaluate":
            from .evaluation import evaluate, format_report

            baseline = None
            if args.baseline:
                try:
                    baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
                except json.JSONDecodeError as error:
                    raise ResearchError("The baseline report is not valid JSON.") from error
            result = evaluate(
                args.state_dir,
                live=args.live,
                judge=args.judge == "llm",
                repeat=args.repeat,
                live_data=args.live_data,
                baseline=baseline,
            )
            if args.out:
                args.out.parent.mkdir(parents=True, exist_ok=True)
                args.out.write_text(json.dumps(result, indent=2), encoding="utf-8")
            print(format_report(result))
            print(f"\nFull report: {args.out or args.state_dir / 'research-evaluation.json'}")
            return 0 if result["passed"] == result["total"] else 1
        elif args.command == "preflight":
            from .hosted_client import agent_mode, hosted_settings

            mode = agent_mode()
            hosted = None
            if mode == "hosted":
                endpoint, name = hosted_settings()
                hosted = {"project_endpoint": endpoint, "agent_name": name}
            configured = True
            detail = "Configuration validated; no network request made."
            auth = api = None
            try:
                live = LiveSettings.from_environment()
                auth, api = live.auth, live.api
            except ConfigurationError as error:
                configured = False
                detail = str(error)
            result = {
                "application": "trading-analytics-research",
                "agent_mode": mode,
                "hosted_target": hosted,
                "hosted_agent_verified": False,
                "read_only": True,
                "model_configured": configured,
                "model_auth": auth,
                "model_api": api,
                "model_detail": detail,
                "live_model_verified": False,
                "azure_deployment_verified": False,
                "sources": [
                    item.model_dump() for item in SourceRegistry(args.state_dir).statuses()
                ],
            }
        elif args.command == "create-ercot-web-agent":
            from . import ercot

            result = ercot.create_web_agent(
                endpoint=os.getenv("FOUNDRY_PROJECT_ENDPOINT", "").strip(),
                name=ercot.web_agent_name(os.getenv("RESEARCH_ERCOT_WEB_AGENT", "")),
                model=os.getenv("RESEARCH_ERCOT_WEB_MODEL", "").strip(),
                connection=os.getenv("RESEARCH_ERCOT_WEB_CONNECTION", "").strip(),
                instance=os.getenv("RESEARCH_ERCOT_WEB_INSTANCE", "").strip(),
            )
        elif args.command == "ui":
            if not 1 <= args.port <= 65535:
                raise ResearchError("--port must be 1-65535.")
            env = dict(os.environ, RESEARCH_STATE_DIR=str(args.state_dir.resolve()))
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
                env=env,
            )
        elif args.command in {
            "feedback",
            "curate",
            "candidate",
            "compare",
            "promote",
            "rollback",
            "improvement-status",
            "improvement-export",
        }:
            from .improvement import ImprovementStore

            store = ImprovementStore(args.state_dir)
            if args.command == "feedback":
                result = store.feedback(
                    args.trace_id,
                    rating=args.rating,
                    category=args.category,
                    expected_behavior=args.expected,
                    notes=args.notes,
                )
            elif args.command == "curate":
                result = store.curate(
                    args.feedback_id,
                    expected_evidence_ids=args.expected_id,
                    required_terms=args.require,
                    forbidden_terms=args.forbid,
                    split=args.split,
                )
            elif args.command == "candidate":
                result = store.candidate(
                    args.name,
                    guidance=args.guidance,
                    retrieval_limit=args.retrieval_limit,
                    tool_description=args.tool_description,
                )
            elif args.command == "compare":
                LiveSettings.from_environment()
                result = asyncio.run(store.compare(args.candidate_id))
            elif args.command == "promote":
                result = store.promote(
                    args.candidate_id,
                    comparison_id=args.comparison,
                    actor=args.actor,
                    approve=args.approve,
                )
            elif args.command == "rollback":
                result = store.rollback(args.version, actor=args.actor, approve=args.approve)
            elif args.command == "improvement-status":
                result = store.status()
            else:
                result = store.export()
                args.out.parent.mkdir(parents=True, exist_ok=True)
                args.out.write_text(json.dumps(result, indent=2), encoding="utf-8")
        else:
            from .hosting import main as serve

            os.environ["RESEARCH_STATE_DIR"] = str(args.state_dir.resolve())
            serve()
            return 0
        print(json.dumps(result, indent=2))
        if args.command == "evaluate" and result.get("passed") != result.get("total"):
            return 1
        if args.command == "compare" and not result.get("valid"):
            return 1
        return 0
    except (ResearchError, ConfigurationError, ValidationError, OSError, ValueError) as error:
        print(
            json.dumps({"error": type(error).__name__, "detail": str(error)}),
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
