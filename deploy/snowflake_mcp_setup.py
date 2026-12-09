"""Preview or explicitly create a single-tool Snowflake-managed MCP server."""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from urllib.parse import urlsplit

BUILTIN_ROLES = {
    "PUBLIC",
    "ACCOUNTADMIN",
    "SECURITYADMIN",
    "SYSADMIN",
    "USERADMIN",
    "ORGADMIN",
    "GLOBALORGADMIN",
}


class SetupError(Exception):
    """A setup failure safe to display without connection or token details."""


def identifier(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,254}", value):
        raise SetupError(
            "Use simple unquoted Snowflake identifiers (letters, digits, underscores)."
        )
    return value.upper()


def qualified(value: str) -> str:
    parts = value.split(".")
    if len(parts) != 3:
        raise SetupError("Object names must have three parts: DATABASE.SCHEMA.OBJECT.")
    return ".".join(identifier(part) for part in parts)


@dataclass(frozen=True)
class Setup:
    account_url: str
    server: str
    search_service: str
    role: str
    tool: str = "research_search"

    def __post_init__(self) -> None:
        try:
            url = urlsplit(self.account_url)
        except ValueError as error:
            raise SetupError("Invalid Snowflake account URL.") from error
        if (
            url.scheme != "https"
            or not re.fullmatch(
                r"[a-z0-9]+(?:-[a-z0-9]+)+\.snowflakecomputing\.(?:com|cn)", url.netloc
            )
            or url.path not in ("", "/")
            or url.query
            or url.fragment
        ):
            raise SetupError(
                "Use an HTTPS organization-account Snowflake URL without credentials, "
                "port, path, query, or underscores."
            )
        object.__setattr__(self, "account_url", f"https://{url.netloc}")
        object.__setattr__(self, "server", qualified(self.server))
        object.__setattr__(self, "search_service", qualified(self.search_service))
        object.__setattr__(self, "role", identifier(self.role))
        if self.role in BUILTIN_ROLES:
            raise SetupError("Select an existing dedicated least-privilege runtime role.")
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", self.tool):
            raise SetupError("Tool names must be 1-64 letters, digits, underscores, or hyphens.")

    @property
    def tool_definition(self) -> dict:
        return {
            "name": self.tool,
            "type": "CORTEX_SEARCH_SERVICE_QUERY",
            "identifier": self.search_service,
            "title": "Research search",
            "description": "Search the fixed public or synthetic research corpus. Read-only.",
        }

    @property
    def create_sql(self) -> str:
        fields = "\n".join(
            f"    {'- ' if index == 0 else '  '}{key}: {json.dumps(value)}"
            for index, (key, value) in enumerate(self.tool_definition.items())
        )
        return (
            f"CREATE MCP SERVER IF NOT EXISTS {self.server}\n"
            f"  FROM SPECIFICATION $$\n  tools:\n{fields}\n  $$;"
        )

    @property
    def grant_sql(self) -> str:
        return f"GRANT USAGE ON MCP SERVER {self.server} TO ROLE {self.role};"

    @property
    def environment(self) -> dict[str, str]:
        database, schema, server = self.server.split(".")
        return {
            "RESEARCH_SNOWFLAKE_MODE": "mcp",
            "RESEARCH_SNOWFLAKE_MCP_URL": (
                f"{self.account_url}/api/v2/databases/{database}/schemas/{schema}/mcp-servers/{server}"
            ),
            "RESEARCH_SNOWFLAKE_MCP_TOOL": self.tool,
        }


def validate_specification(raw: str | dict, setup: Setup) -> None:
    try:
        spec = json.loads(raw) if isinstance(raw, str) else raw
    except (ValueError, TypeError) as error:
        raise SetupError(
            "Cannot parse the existing MCP server specification; no grant issued."
        ) from error
    if (
        not isinstance(spec, dict)
        or set(spec) - {"version", "tools"}
        or spec.get("version", 1) != 1
        or spec.get("tools") != [setup.tool_definition]
    ):
        raise SetupError(
            "Existing MCP server specification differs; no grant issued. "
            "Inspect it with its owner or choose a new server name. No replacement is performed."
        )


def apply(setup: Setup, cursor) -> None:
    cursor.execute("SELECT CURRENT_ROLE()")
    row = cursor.fetchone()
    if not row or str(row[0]).upper() in BUILTIN_ROLES | {setup.role}:
        raise SetupError(
            "Use a separate delegated setup role, not the runtime role, "
            "a built-in administrative role or PUBLIC."
        )
    cursor.execute("USE SECONDARY ROLES NONE")
    cursor.execute(setup.create_sql)
    cursor.execute(f"DESCRIBE MCP SERVER {setup.server}")
    columns = [column[0].lower() for column in cursor.description]
    row = cursor.fetchone()
    if row is None or "server_spec" not in columns:
        raise SetupError("DESCRIBE did not return server_spec; no grant issued.")
    validate_specification(row[columns.index("server_spec")], setup)
    cursor.execute(setup.grant_sql)


def connect_and_apply(setup: Setup, connection_name: str) -> None:
    try:
        import snowflake.connector
    except ImportError as error:
        raise SetupError(
            'Install the Snowflake extra: python -m pip install -e ".[snowflake]"'
        ) from error
    try:
        with snowflake.connector.connect(connection_name=connection_name) as connection:
            with connection.cursor() as cursor:
                # The named connection must not accidentally target another account.
                if str(connection.host).lower() != urlsplit(setup.account_url).hostname:
                    raise SetupError(
                        "Named connection host does not match --account-url; no SQL run."
                    )
                apply(setup, cursor)
    except (snowflake.connector.Error, ValueError) as error:
        raise SetupError(
            "Snowflake setup failed. Check the named connection, delegated grants and server "
            "definition in Snowsight. Driver details are suppressed to protect credentials. "
            "Earlier DDL may have committed; rerunning is safe after resolving the failure."
        ) from error


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--account-url", required=True, help="https://organization-account.snowflakecomputing.com"
    )
    parser.add_argument("--server", required=True, help="DATABASE.SCHEMA.MCP_SERVER")
    parser.add_argument(
        "--search-service", required=True, help="DATABASE.SCHEMA.EXISTING_SEARCH_SERVICE"
    )
    parser.add_argument("--role", required=True, help="Existing dedicated runtime role")
    parser.add_argument(
        "--tool", default="research_search", help="Exact MCP tool name, case-sensitive"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Preview SQL only (the default)")
    mode.add_argument(
        "--apply", action="store_true", help="Connect and create if absent; never replace"
    )
    parser.add_argument(
        "--connection", help="Named Snowflake Python Connector connection (setup identity)"
    )
    parser.add_argument(
        "--confirm-server", help="With --apply, repeat the fully qualified server name"
    )
    args = parser.parse_args(argv)
    try:
        setup = Setup(args.account_url, args.server, args.search_service, args.role, args.tool)
        if args.apply:
            if not args.connection or args.confirm_server != setup.server:
                raise SetupError(
                    "--apply requires --connection and --confirm-server matching the uppercase "
                    "DATABASE.SCHEMA.MCP_SERVER exactly."
                )
            connect_and_apply(setup, args.connection)
            print("MCP server specification verified; runtime USAGE granted.")
        else:
            print("-- SQL preview only; no connection made.")
            print(setup.create_sql)
            print(f"DESCRIBE MCP SERVER {setup.server};")
            print("-- STOP on any specification mismatch. --apply checks before granting USAGE.")
            print(setup.grant_sql)
        print(
            "-- Adapter settings (set RESEARCH_SNOWFLAKE_MCP_TOKEN separately in a secret store):"
        )
        print(json.dumps(setup.environment, indent=2))
    except SetupError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
