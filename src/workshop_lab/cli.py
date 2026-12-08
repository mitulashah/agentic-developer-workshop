import argparse
import sys

from . import __version__

APPS = {
    "research": "Research agent, sources, PDFs, UI and evaluations.",
    "contracts": "Contract comparison app, extractors and evaluations.",
    "finance": "Finance analysis app, sources and evaluations.",
}


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        prog="workshop_lab", description="Trading Analytics & Research lab."
    )
    root.add_argument("--version", action="version", version=__version__)
    commands = root.add_subparsers(dest="command", required=True)
    for name, help_text in APPS.items():
        commands.add_parser(name, help=help_text, add_help=False)
    return root


def main(argv: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if argv is None else argv
    command = arguments[0] if arguments else None
    if command == "research":
        from .research.cli import main as research_main

        return research_main(arguments[1:])
    if command == "contracts":
        from .contracts.cli import main as contracts_main

        return contracts_main(arguments[1:])
    if command == "finance":
        from .finance.cli import main as finance_main

        return finance_main(arguments[1:])
    parser().parse_args(arguments)
    return 2
