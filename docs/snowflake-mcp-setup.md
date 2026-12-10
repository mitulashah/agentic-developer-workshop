# Snowflake-managed MCP setup (one-off)

Expose one existing Cortex Search service as a fixed read-only tool for the research
adapter. No separate MCP hosting service is needed. The setup utility previews SQL
by default; it connects only with `--apply` and an exact server-name confirmation.
It never replaces or deletes a resource.

## Prerequisites and costs

- Python 3.11 or later and this repository. Preview needs only the Python standard
  library. Applying also needs `python -m pip install -c requirements.lock -e ".[snowflake]"`.
- A Snowflake account with managed MCP and Cortex Search available in its region,
  an existing database/schema, and a curated Cortex Search service. Use public or
  synthetic data only. Do not expose customer records or secrets.
- Separate delegated setup and runtime roles, and a runtime user. An authorized
  object owner or grant administrator provides the grants below. **ACCOUNTADMIN is
  not required** and the utility refuses built-in administrative roles.
- An approved network policy allowing the local client's outbound IP address.
  Hosted clients need their actual egress addresses allowed, not your browser's IP.
  Keep the network policy and PAT authentication policy enabled; do not bypass them.

Snowflake charges for the underlying services: Cortex Search index initialization
and refresh use warehouse compute and embedding tokens; serving compute can accrue
even without queries, and the index consumes storage. Cloud services and any
applicable network costs also apply. Review the current
[Cortex Search cost categories](https://docs.snowflake.com/en/user-guide/snowflake-cortex/cortex-search/cortex-search-costs)
and your account's rates before creating or enabling a service. This utility
creates only the MCP server and its runtime USAGE grant, not the search service,
warehouse, data, roles, users, network policies, PATs or OAuth integrations.

## 1. Prepare the fixed search service

The adapter requests `columns: ["id", "observed_at", "text", "units"]` explicitly.
Configure all four as returned source-query columns and attribute columns, with
`text` as the search column. Use quoted lowercase aliases so column names match
the requested names exactly; unquoted Snowflake identifiers become uppercase.

| Column | Required content |
| --- | --- |
| `id` | Stable, nonempty source record ID; never a generated retrieval-time ID |
| `observed_at` | Original observation date as an ISO 8601 string with timezone, such as `2026-01-15T12:00:00+00:00` |
| `text` | Searchable research text, preserving exact quantities and their meaning |
| `units` | Explicit units such as `MWh`, or `not applicable` for narrative-only evidence |

Retrieving a historical observation does not make it current. Do not substitute
retrieval time for `observed_at`. Keep IDs stable for citations. The adapter supplies
the Snowflake provider, live provenance and retrieval timestamp separately.

If a suitable service already exists, inspect its source query and indexed corpus
with its owner; do not recreate it. If needed, a service owner can create a **new**
service explicitly after approving its costs. This example uses an existing public
or synthetic source table with the four lowercase columns and an existing warehouse:

```sql
CREATE CORTEX SEARCH SERVICE IF NOT EXISTS RESEARCH.DATA.PUBLIC_SEARCH
  ON "text"
  ATTRIBUTES "id", "observed_at", "text", "units"
  WAREHOUSE = RESEARCH_WH
  TARGET_LAG = '1 day'
  AS SELECT "id", "observed_at", "text", "units"
     FROM RESEARCH.DATA.PUBLIC_RESEARCH;

DESCRIBE CORTEX SEARCH SERVICE RESEARCH.DATA.PUBLIC_SEARCH;
```

`IF NOT EXISTS` does not reconcile a different existing definition. Stop and choose
a new name or ask the owner to resolve differences; do not replace a shared
service. Creating the service requires `CREATE CORTEX SEARCH SERVICE` on its
schema, SELECT on its source objects, USAGE on its warehouse and parent objects,
and `SNOWFLAKE.CORTEX_EMBED_USER` (or `SNOWFLAKE.CORTEX_USER`) for its owner.
The [CREATE reference](https://docs.snowflake.com/en/sql-reference/sql/create-cortex-search)
also describes change tracking and source-query requirements.

**Cortex Search runs with its owner's rights.** A user with USAGE can search any
data indexed by the service, even without SELECT on the source table. Caller row
policies, a client-selected `columns` list, and optional search filters are not
isolation controls for an overbroad index. Approve the entire corpus before
granting USAGE; use a separate service for each intended access boundary.

## 2. Delegate privileges

The examples use existing roles `RESEARCH_MCP_SETUP` and `RESEARCH_MCP_READER`,
an existing user `WORKSHOP_READER`, and existing schemas `RESEARCH.MCP` and
`RESEARCH.DATA`. Substitute your own simple unquoted object names.

Have the appropriate object owners or delegated grant administrator execute:

```sql
-- Setup identity: creates the MCP server and owns that server, not the data.
GRANT USAGE ON DATABASE RESEARCH TO ROLE RESEARCH_MCP_SETUP;
GRANT USAGE ON SCHEMA RESEARCH.MCP TO ROLE RESEARCH_MCP_SETUP;
GRANT CREATE MCP SERVER ON SCHEMA RESEARCH.MCP TO ROLE RESEARCH_MCP_SETUP;
GRANT USAGE ON SCHEMA RESEARCH.DATA TO ROLE RESEARCH_MCP_SETUP;
GRANT USAGE ON CORTEX SEARCH SERVICE RESEARCH.DATA.PUBLIC_SEARCH
  TO ROLE RESEARCH_MCP_SETUP;

-- Runtime identity: no CREATE, ownership, write privileges or arbitrary SQL tool.
GRANT USAGE ON DATABASE RESEARCH TO ROLE RESEARCH_MCP_READER;
GRANT USAGE ON SCHEMA RESEARCH.MCP TO ROLE RESEARCH_MCP_READER;
GRANT USAGE ON SCHEMA RESEARCH.DATA TO ROLE RESEARCH_MCP_READER;
GRANT USAGE ON CORTEX SEARCH SERVICE RESEARCH.DATA.PUBLIC_SEARCH
  TO ROLE RESEARCH_MCP_READER;
GRANT ROLE RESEARCH_MCP_READER TO USER WORKSHOP_READER;
```

The setup utility adds USAGE on the MCP server only after checking its definition.
If the search service is in another database, grant USAGE on that database and
schema to both roles too. In a managed-access schema, its owner or a delegated
grant administrator must authorize the MCP grant; being its creator alone may not
be sufficient.

Review existing role inheritance and `PUBLIC` privileges; additive grants cannot
remove unrelated access a reused role already has. Use dedicated roles, not a
general analyst role. The runtime role needs neither SELECT on source tables nor
the setup role. If your MCP session requires a default warehouse, the user owner
can set `DEFAULT_ROLE = RESEARCH_MCP_READER` and `DEFAULT_WAREHOUSE = RESEARCH_WH`
on the user; grant the runtime role USAGE on that warehouse only as required.

## 3. Preview, then apply

Run from the repository root; the first command is entirely offline:

```powershell
python deploy\snowflake_mcp_setup.py `
  --account-url https://example-workshop.snowflakecomputing.com `
  --server RESEARCH.MCP.RESEARCH_MCP `
  --search-service RESEARCH.DATA.PUBLIC_SEARCH `
  --role RESEARCH_MCP_READER `
  --tool research_search `
  --dry-run
```

Expected output: `CREATE MCP SERVER IF NOT EXISTS`, `DESCRIBE MCP SERVER`,
the conditional-on-review USAGE grant, and nonsecret adapter settings. The server
specification contains exactly one `CORTEX_SEARCH_SERVICE_QUERY` tool with the
fixed service identifier. It never includes `SYSTEM_EXECUTE_SQL`, Analyst,
an agent, or a generic procedure. The SQL preview is for review: do not run its
grant on an existing server without comparing the complete specification.

For guarded execution, configure a named **Snowflake Python Connector** connection
called `workshop_setup` using its
[connections.toml instructions](https://docs.snowflake.com/en/developer-guide/python-connector/python-connector-connect).
Select `RESEARCH_MCP_SETUP` as that connection's role and the same account host
shown above. Use your organization's approved setup authentication, such as
interactive browser sign-in. This setup connection is separate from the runtime
PAT. Never pass credentials as command-line arguments.

```powershell
python deploy\snowflake_mcp_setup.py `
  --account-url https://example-workshop.snowflakecomputing.com `
  --server RESEARCH.MCP.RESEARCH_MCP `
  --search-service RESEARCH.DATA.PUBLIC_SEARCH `
  --role RESEARCH_MCP_READER `
  --tool research_search `
  --apply --connection workshop_setup `
  --confirm-server RESEARCH.MCP.RESEARCH_MCP
```

The utility checks the connection host and primary role, disables secondary roles,
creates only if absent, describes the resulting server, and compares its complete
tool definition before granting USAGE. An extra tool or mismatched definition
fails without granting access; the existing server is left untouched. Repeating
the same setup safely rechecks and regrants. There is no update, replacement,
deletion or token-creation command. Only the server owner should change its
definition, and not concurrently with setup.

Snowflake DDL commits independently. If a later check or grant fails, a newly
created server can remain owned by the setup role; inspect it, resolve the reported
issue and rerun. The utility does not roll back by deleting anything.

## 4. Use a short-lived, role-restricted local PAT

Sign in as the runtime user in Snowsight. Under account settings, generate a
programmatic access token, choose **one specific role**, select
`RESEARCH_MCP_READER`, and use a short expiry (for example seven days, subject to
your authentication policy). The role must already be granted to the user.
Keep the token-generation result private; the secret is shown only once.

The equivalent SQL, executed privately as the runtime user, is:

```sql
ALTER USER ADD PROGRAMMATIC ACCESS TOKEN research_mcp_local
  ROLE_RESTRICTION = 'RESEARCH_MCP_READER'
  DAYS_TO_EXPIRY = 7;
```

Do not include that statement in an automated setup transcript: its output contains
the token. On reruns, reuse a valid PAT or perform an intentional rotation with a
new name, update your secret store, then revoke the old token in Snowsight. The
setup utility never reads, generates or prints a PAT.

Configure these values in the server-side adapter process:

```powershell
$env:RESEARCH_SNOWFLAKE_MODE = "mcp"
$env:RESEARCH_SNOWFLAKE_MCP_URL = "https://example-workshop.snowflakecomputing.com/api/v2/databases/RESEARCH/schemas/MCP/mcp-servers/RESEARCH_MCP"
$env:RESEARCH_SNOWFLAKE_MCP_TOOL = "research_search"
$env:RESEARCH_SNOWFLAKE_MCP_TOKEN = Read-Host "Snowflake PAT" -MaskInput
```

`-MaskInput` requires PowerShell 7.1 or later. A secret-store injection is preferred
for repeat use. Do not echo the environment, enable HTTP debug logging, paste
tokens in URLs, commit them, or put them in browser/client configuration.
The URL is Snowflake's MCP endpoint, **not** a SQL endpoint and not a
`cortex-search-services/...:query` URL. Use hyphens, not underscores, in the account
hostname. The tool name must match exactly, including case.

## 5. Optional Entra External OAuth for hosted clients

Snowflake documents Microsoft Entra ID External OAuth and its binding to managed
MCP servers. This is a separate identity-administrator setup, not an automatic
effect of setting `FOUNDRY_PROJECT_ENDPOINT` or signing in with Azure CLI.

Follow Snowflake's
[Entra External OAuth guide](https://docs.snowflake.com/en/user-guide/oauth-azure)
to register a single-tenant resource API and client. For a service acting as
itself, assign an application role representing
`session:role:RESEARCH_MCP_READER` and request the resource API's `/.default`
scope. For delegated user access, configure the delegated flow instead. Map an
actual claim in the issued token to an existing Snowflake user's login name; an
app-only token has no user `upn`, so it needs an appropriate stable app identity
claim (such as `sub`) and matching Snowflake service user.

A delegated role with account-level `CREATE INTEGRATION` can create the integration;
it need not be ACCOUNTADMIN. Coordinate this change with the identity/security
owner. Use a new integration name and never replace an existing integration.
Fill these placeholders from the actual tenant metadata and token audience:

```sql
CREATE SECURITY INTEGRATION RESEARCH_MCP_ENTRA
  TYPE = EXTERNAL_OAUTH
  ENABLED = TRUE
  EXTERNAL_OAUTH_TYPE = AZURE
  EXTERNAL_OAUTH_ISSUER = '<exact issuer from tenant metadata>'
  EXTERNAL_OAUTH_JWS_KEYS_URL = '<tenant JWKS URL>'
  EXTERNAL_OAUTH_AUDIENCE_LIST = ('<resource API application ID URI>')
  EXTERNAL_OAUTH_TOKEN_USER_MAPPING_CLAIM = 'sub'
  EXTERNAL_OAUTH_SNOWFLAKE_USER_MAPPING_ATTRIBUTE = 'LOGIN_NAME'
  EXTERNAL_OAUTH_ALLOWED_ROLES_LIST = ('RESEARCH_MCP_READER')
  EXTERNAL_OAUTH_ANY_ROLE_MODE = DISABLE;

DESCRIBE SECURITY INTEGRATION RESEARCH_MCP_ENTRA;
```

On repeat, describe and verify the existing integration rather than rerunning its
CREATE. The schema owner then binds a **dedicated MCP schema**:

```sql
ALTER SCHEMA RESEARCH.MCP
  SET OAUTH_AUTHORIZATION_SERVER = RESEARCH_MCP_ENTRA;
ALTER SCHEMA RESEARCH.MCP
  SET OAUTH_SCOPES_SUPPORTED = 'session:role:RESEARCH_MCP_READER';
```

Review existing inherited bindings first: these parameters affect **every MCP
server in the schema**, not just this server. Avoid account-wide changes.
The binding advertises the external issuer through Protected Resource Metadata
and rejects OAuth tokens from other issuers; scopes advertised there do not grant
roles. Keep any-role and secondary-role activation disabled and grant only the
runtime role to the mapped service user.

An OAuth-capable hosted MCP client must acquire and refresh an access token for
this Snowflake resource, send it as a bearer token, and have permitted network
egress. The workshop's four environment settings do not configure an OAuth flow
or token refresh; do not treat `RESEARCH_SNOWFLAKE_MCP_TOKEN` as a managed identity
integration or assume automatic refresh. Azure-hosted identity/token acquisition
needs separate client support and a real deployed call before use.

## 6. Check the connection

Use the adapter or an approved MCP client with the URL, tool name and secret.
For raw HTTP clients, Snowflake documents `Authorization: Bearer <secret>`,
`Content-Type: application/json` and
`Accept: application/json, text/event-stream`; the PAT type header
`X-Snowflake-Authorization-Token-Type: PROGRAMMATIC_ACCESS_TOKEN` is optional.
Complete MCP initialization as required by the client, then inspect `tools/list`.
It should expose only `research_search` with `query` and optional
`columns`, `filter` and `limit`. There is no `outputSchema`; inspect the actual
result with the approved public/synthetic corpus.

Example `tools/call` request body (no secret in the body):

```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "method": "tools/call",
  "params": {
    "name": "research_search",
    "arguments": {
      "query": "power demand",
      "columns": ["id", "observed_at", "text", "units"],
      "limit": 5
    }
  }
}
```

Confirm nonempty stable IDs, timezone-aware observation dates, exact units and
source text in returned rows before enabling agent use. Missing columns or
malformed rows must be fixed in the curated service, not fabricated by the client.
Do not send SQL as the query or add a general-purpose SQL execution tool.

| Symptom | Check |
| --- | --- |
| Authentication fails | PAT expiry, role restriction, user role grant, authentication policy and actual client egress IP |
| Tools missing or forbidden | USAGE on the MCP server plus parent database/schema |
| Search tool fails | USAGE on its fixed search service and parent objects; service is populated |
| Session initialization fails | User's default role/warehouse and warehouse USAGE, if required by the client |
| Only text is returned | Client must request all four columns with their exact lowercase names |
| Setup refuses an existing server | Compare `DESCRIBE MCP SERVER` with the preview; choose a fresh name instead of replacing it |
| OAuth rejected | Exact issuer, audience, role claim, mapped user and schema binding; no PAT or local fallback |

Offline checks, which need no Snowflake account:

```powershell
python -m pytest deploy\test_snowflake_mcp_setup.py
python -m ruff check deploy\snowflake_mcp_setup.py deploy\test_snowflake_mcp_setup.py
python -m ruff format --check deploy\snowflake_mcp_setup.py deploy\test_snowflake_mcp_setup.py
```

Live validation requires a Snowflake account, approved privileges and a real tool
call. Preview and offline tests create no resources and do not establish that a
live or hosted connection works.

## References

- [Snowflake-managed MCP server: endpoint, tool types, grants, PAT and External OAuth](https://docs.snowflake.com/en/user-guide/snowflake-cortex/cortex-agents-mcp)
- [CREATE MCP SERVER specification](https://docs.snowflake.com/en/sql-reference/sql/create-mcp-server)
- [Cortex Search parameters, access and owner's-rights behavior](https://docs.snowflake.com/en/user-guide/snowflake-cortex/cortex-search/query-cortex-search-service)
- [Programmatic access token requirements and rotation](https://docs.snowflake.com/en/user-guide/programmatic-access-tokens)
- [External OAuth SQL reference](https://docs.snowflake.com/en/sql-reference/sql/create-security-integration-oauth-external)
