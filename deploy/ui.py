"""Explicit optional UI deployment, sharing only allowlisted agent environment values."""

import argparse
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "optional" / "ui"
SHARED = (
    "AZURE_SUBSCRIPTION_ID",
    "AZURE_TENANT_ID",
    "AZURE_LOCATION",
    "AI_SERVICES_LOCATION",
    "AZURE_AI_PROJECT_ID",
    "AZURE_AI_MODEL_DEPLOYMENT_NAME",
    "FOUNDRY_AGENT_NAME",
    "AZURE_PRINCIPAL_ID",
    "AZURE_PRINCIPAL_TYPE",
)


def azd(*args: str, cwd: Path = ROOT, capture: bool = False) -> str:
    result = subprocess.run(
        ["azd", "--cwd", str(cwd), *args],
        check=True,
        text=True,
        stdout=subprocess.PIPE if capture else None,
    )
    return result.stdout or ""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("research", "contracts", "finance", "down"))
    parser.add_argument("--environment", help="Root agent azd environment; defaults to selected.")
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    root_args = ["--environment", args.environment] if args.environment else []
    values = json.loads(azd("env", "get-values", *root_args, "-o", "json", capture=True))
    name = values["AZURE_ENV_NAME"] + "-ui"
    env_args = ["--environment", name]
    env_file = UI / ".azure" / name / ".env"
    if args.action == "down":
        if env_file.is_file():
            azd("down", *env_args, cwd=UI)
        else:
            print("No optional UI environment to delete.")
        return
    if not values.get("AZURE_AI_PROJECT_ID"):
        parser.error("Provision the root agent project first.")
    if not env_file.is_file():
        azd(
            "env",
            "new",
            name,
            "--subscription",
            values["AZURE_SUBSCRIPTION_ID"],
            "--location",
            values["AZURE_LOCATION"],
            cwd=UI,
        )
    for key in SHARED:
        if values.get(key):
            azd("env", "set", key, values[key], *env_args, cwd=UI)
    azd("env", "set", f"DEPLOY_{args.action.upper()}_UI", "true", *env_args, cwd=UI)
    azd("provision", *env_args, *(["--preview"] if args.preview else []), cwd=UI)
    if not args.preview:
        azd("deploy", f"{args.action}-ui", *env_args, cwd=UI)
        print(azd("env", "get-value", f"{args.action.upper()}_UI_URL", *env_args, cwd=UI))


if __name__ == "__main__":
    try:
        main()
    except (subprocess.CalledProcessError, KeyError, ValueError, OSError) as error:
        raise SystemExit(f"Optional UI deployment failed ({type(error).__name__}).") from None
