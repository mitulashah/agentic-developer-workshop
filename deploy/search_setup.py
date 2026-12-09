"""One-off Azure AI Search setup: custom indexer pipeline plus Foundry IQ knowledge source.

Creates (or updates) the blob data source, index, skillset (Document Intelligence layout
markdown, split, APIM embeddings), indexer, searchIndex knowledge source and knowledge base
on an existing search service. Every setting comes from a flag or environment variable;
see docs/ai-search-setup.md.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from workshop_lab.research.azure_search import NAME_VARIABLES, ResearchSearch  # noqa: E402
from workshop_lab.research.models import ResearchError  # noqa: E402

SETTINGS = (
    ("endpoint", "RESEARCH_SEARCH_ENDPOINT", "https://<service>.search.windows.net"),
    ("storage_resource_id", "RESEARCH_SEARCH_STORAGE_RESOURCE_ID", "storage account ID"),
    ("container", "RESEARCH_SEARCH_STORAGE_CONTAINER", "blob container (research-reports)"),
    ("embedding_url", "RESEARCH_SEARCH_EMBEDDING_URL", "APIM embedding endpoint"),
    ("embedding_auth_resource_id", "RESEARCH_SEARCH_EMBEDDING_AUTH_RESOURCE_ID", "api://<app>"),
    ("embedding_dimensions", "RESEARCH_SEARCH_EMBEDDING_DIMENSIONS", "vector size"),
    ("ai_services_url", "RESEARCH_SEARCH_AI_SERVICES_URL", "AI Services endpoint"),
    ("discipline", "RESEARCH_SEARCH_DISCIPLINE", "discipline metadata (research)"),
    *((key, variable, f"{key.replace('_', ' ')} name") for key, variable in NAME_VARIABLES.items()),
)
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]")


def parse(argv: list[str] | None = None) -> argparse.Namespace:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--env-file", type=Path, help="Fill unset settings from a .env file.")
    for key, variable, meaning in SETTINGS:
        common.add_argument(f"--{key.replace('_', '-')}", dest=key, help=f"{meaning} [{variable}]")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)

    def command(name: str, help: str) -> argparse.ArgumentParser:
        return commands.add_parser(name, help=help, parents=[common])

    create = command("create", "Create or update every search object.")
    create.add_argument("--dry-run", action="store_true", help="Print definitions; no calls.")
    create.add_argument("--out", type=Path, help="With --dry-run, also write one JSON per object.")
    create.add_argument("--skip-knowledge-base", action="store_true")
    upload = command("upload", "Upload PDFs to the container and run the indexer.")
    upload.add_argument("files", nargs="+", type=Path)
    run = command("run", "Run the indexer now.")
    run.add_argument("--reset", action="store_true", help="Reprocess every blob.")
    command("status", "Show indexer status and index chunk count.")
    delete = command("delete", "Delete the search objects (blobs are kept).")
    delete.add_argument("--yes", action="store_true", help="Confirm deletion.")
    delete.add_argument("--skip-knowledge-base", action="store_true")
    return parser.parse_args(argv)


def settings(args: argparse.Namespace, environ=None) -> dict:
    """Flags win over environment variables, which win over the --env-file."""
    environ = dict(os.environ if environ is None else environ)
    if args.env_file:
        from dotenv import dotenv_values

        if not args.env_file.is_file():
            raise ResearchError(f"--env-file {args.env_file} does not exist.")
        for key, value in dotenv_values(args.env_file).items():
            environ.setdefault(key, value or "")
    for key, variable, _ in SETTINGS:
        value = getattr(args, key, None)
        if value is not None:
            environ[variable] = value
    return environ


def upload(search: ResearchSearch, files: list[Path]) -> list[dict]:
    receipts = []
    for path in files:
        if path.suffix.lower() != ".pdf" or not path.is_file():
            raise ResearchError(f"{path} is not a PDF file.")
        data = path.read_bytes()
        name = _UNSAFE.sub("_", path.name)[:120]
        receipts.append(search.upload_document(data, name, hashlib.sha256(data).hexdigest()))
    return receipts


def main(argv: list[str] | None = None, environ=None, **search_options) -> int:
    args = parse(argv)
    try:
        values = settings(args, environ)
        if not str(values.get("RESEARCH_SEARCH_ENDPOINT") or "").strip():
            raise ResearchError("Set --endpoint or RESEARCH_SEARCH_ENDPOINT.")
        search = ResearchSearch.from_environment(values, **search_options)
        if args.command == "create" and args.dry_run:
            definitions = search.definitions(not args.skip_knowledge_base)
            if args.out:
                args.out.mkdir(parents=True, exist_ok=True)
                for path, body in definitions:
                    kind = path.split("(")[0].strip("/")
                    (args.out / f"{kind}-{body['name']}.json").write_text(
                        json.dumps(body, indent=2) + "\n", encoding="utf-8"
                    )
            result = [{"method": "PUT", "path": path, "body": body} for path, body in definitions]
        elif args.command == "create":
            result = search.setup(not args.skip_knowledge_base)
        elif args.command == "upload":
            result = upload(search, args.files)
        elif args.command == "run":
            if args.reset:
                search.reset_indexer()
            result = {"reset": args.reset, "run": search.run_indexer()}
        elif args.command == "status":
            result = {**search.indexer_status(), **search.index_stats()}
        elif not args.yes:
            raise ResearchError("delete removes the search objects; rerun with --yes.")
        else:
            result = search.teardown(not args.skip_knowledge_base)
    except ResearchError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
