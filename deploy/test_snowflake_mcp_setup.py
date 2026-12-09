"""Offline tests: python -m pytest deploy/test_snowflake_mcp_setup.py."""

import contextlib
import io
import json
import types
import unittest
from unittest.mock import MagicMock, patch

from deploy import snowflake_mcp_setup as helper

Setup = helper.Setup
SetupError = helper.SetupError


class Cursor:
    def __init__(self, specification, role="WORKSHOP_SETUP"):
        self.specification = specification
        self.role = role
        self.statements = []
        self.description = [("name",), ("server_spec",)]

    def execute(self, sql):
        self.statements.append(sql)

    def fetchone(self):
        if self.statements[-1] == "SELECT CURRENT_ROLE()":
            return (self.role,)
        return ("RESEARCH_MCP", json.dumps(self.specification))


class SnowflakeMcpSetupTests(unittest.TestCase):
    def setUp(self):
        self.setup = Setup(
            "https://example-workshop.snowflakecomputing.com/",
            "research.mcp.research_mcp",
            "research.data.public_search",
            "research_reader",
        )

    def test_preview_is_offline_and_never_reads_or_prints_runtime_token(self):
        output = io.StringIO()
        with (
            patch.object(helper, "connect_and_apply") as connect,
            patch.dict("os.environ", {"RESEARCH_SNOWFLAKE_MCP_TOKEN": "secret-canary"}),
            contextlib.redirect_stdout(output),
        ):
            code = helper.main(
                [
                    "--account-url",
                    self.setup.account_url,
                    "--server",
                    self.setup.server,
                    "--search-service",
                    self.setup.search_service,
                    "--role",
                    self.setup.role,
                    "--dry-run",
                ]
            )
        self.assertEqual(code, 0)
        connect.assert_not_called()
        text = output.getvalue()
        self.assertNotIn("secret-canary", text)
        self.assertIn("CREATE MCP SERVER IF NOT EXISTS RESEARCH.MCP.RESEARCH_MCP", text)
        self.assertNotIn("OR REPLACE", text)
        self.assertNotIn("DROP ", text)
        self.assertIn("/api/v2/databases/RESEARCH/schemas/MCP/mcp-servers/RESEARCH_MCP", text)

    def test_repeated_apply_verifies_same_specification_before_grant(self):
        cursor = Cursor({"version": 1, "tools": [self.setup.tool_definition]})
        helper.apply(self.setup, cursor)
        helper.apply(self.setup, cursor)
        self.assertEqual(cursor.statements.count(self.setup.grant_sql), 2)
        for index, sql in enumerate(cursor.statements):
            if sql == self.setup.grant_sql:
                self.assertEqual(
                    cursor.statements[index - 1], f"DESCRIBE MCP SERVER {self.setup.server}"
                )

    def test_existing_different_or_expanded_server_never_receives_grant(self):
        tool = self.setup.tool_definition
        for spec in (
            {"tools": [{**tool, "identifier": "OTHER.DATA.SERVICE"}]},
            {"tools": [tool, {**tool, "name": "another_tool"}]},
            {"tools": [tool], "tool_config": [{"selection": "all"}]},
            {"tools": [{**tool, "type": "SYSTEM_EXECUTE_SQL"}]},
            {"version": 2, "tools": [tool]},
            [],
        ):
            with self.subTest(spec=spec):
                cursor = Cursor(spec)
                with self.assertRaises(SetupError):
                    helper.apply(self.setup, cursor)
                self.assertNotIn(self.setup.grant_sql, cursor.statements)

    def test_malformed_describe_and_admin_role_fail_closed(self):
        with self.assertRaises(SetupError):
            helper.validate_specification("not JSON", self.setup)
        for role in ("ACCOUNTADMIN", "PUBLIC", self.setup.role):
            cursor = Cursor({}, role=role)
            with self.subTest(role=role), self.assertRaises(SetupError):
                helper.apply(self.setup, cursor)
            self.assertEqual(cursor.statements, ["SELECT CURRENT_ROLE()"])
        cursor = Cursor({})
        cursor.description = [("name",)]
        with self.assertRaises(SetupError):
            helper.apply(self.setup, cursor)
        self.assertNotIn(self.setup.grant_sql, cursor.statements)

    def test_connection_host_mismatch_runs_no_sql_and_driver_errors_hide_secrets(self):
        class DriverError(Exception):
            pass

        snowflake = types.ModuleType("snowflake")
        connector = types.ModuleType("snowflake.connector")
        snowflake.connector = connector
        connector.Error = DriverError
        connector.connect = MagicMock()
        connection = connector.connect.return_value.__enter__.return_value
        connection.host = "other-account.snowflakecomputing.com"
        with patch.dict("sys.modules", {"snowflake": snowflake, "snowflake.connector": connector}):
            with self.assertRaisesRegex(SetupError, "host does not match"):
                helper.connect_and_apply(self.setup, "workshop_setup")
            connection.cursor.return_value.__enter__.return_value.execute.assert_not_called()
            connector.connect.side_effect = DriverError("token=secret-canary")
            with self.assertRaises(SetupError) as failure:
                helper.connect_and_apply(self.setup, "workshop_setup")
            self.assertNotIn("secret-canary", str(failure.exception))
            self.assertIn("details are suppressed", str(failure.exception))

    def test_identifiers_and_urls_cannot_inject_sql_yaml_or_credentials(self):
        defaults = dict(
            account_url=self.setup.account_url,
            server=self.setup.server,
            search_service=self.setup.search_service,
            role=self.setup.role,
            tool=self.setup.tool,
        )
        for field, value in (
            ("server", "DB.SCHEMA.X; DROP DATABASE DB"),
            ("server", '"MixedCase".SCHEMA.X'),
            ("search_service", "DB.SERVICE"),
            ("role", "PUBLIC"),
            ("role", "ACCOUNTADMIN"),
            ("role", "R';"),
            ("tool", "search\nother: tool"),
            ("account_url", "http://example-workshop.snowflakecomputing.com"),
            ("account_url", "https://example_workshop.snowflakecomputing.com"),
            ("account_url", "https://example-workshop.snowflakecomputing.com.evil.example"),
            ("account_url", "https://secret@example-workshop.snowflakecomputing.com"),
            ("account_url", "https://example-workshop.snowflakecomputing.com/?token=secret"),
        ):
            with self.subTest(field=field, value=value), self.assertRaises(SetupError):
                Setup(**{**defaults, field: value})

    def test_apply_requires_exact_confirmation_before_connecting(self):
        with (
            patch.object(helper, "connect_and_apply") as connect,
            contextlib.redirect_stderr(io.StringIO()),
        ):
            code = helper.main(
                [
                    "--account-url",
                    self.setup.account_url,
                    "--server",
                    self.setup.server,
                    "--search-service",
                    self.setup.search_service,
                    "--role",
                    self.setup.role,
                    "--apply",
                    "--connection",
                    "workshop_setup",
                    "--confirm-server",
                    "OTHER.SCHEMA.SERVER",
                ]
            )
        self.assertEqual(code, 2)
        connect.assert_not_called()


if __name__ == "__main__":
    unittest.main()
