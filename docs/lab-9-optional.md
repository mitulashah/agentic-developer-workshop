# Lab 9, optional: Power BI, Foundry IQ, agent evaluation and deployment

This lab connects the finance app from Lab 8 to Power BI and Foundry IQ
through configuration and evaluates the `finance-analyst` agent from a local
app. Skip any part you don't have access to.

| Swap | Setting | Service |
|---|---|---|
| Ledger source | `FINANCE_SOURCE=power-bi` or **Source: Power BI** | A Power BI semantic model queried with DAX through the Fabric IQ MCP server's `ExecuteQuery` tool |
| Context | `KB_MCP_ENDPOINT` | A Foundry IQ knowledge base MCP endpoint (`knowledge_base_retrieve` tool) |

Use only the fictional samples or data you are allowed to send to these
services. Model, search and capacity use may incur charges.

## 1. Load the ledger from Power BI

**Objective:** run the same analyses over a Power BI semantic model.
**Prerequisites:** Lab 8; a Power BI semantic model with a `Finance` table
holding the six ledger columns (import `fixtures\finance\northwind-fy2026.xlsx`
in Power BI Desktop and publish it, or use your own model); the Fabric IQ MCP
server enabled for your tenant; build permission on the model; and Azure CLI
sign-in (`az login`) as a user. The Fabric IQ MCP server uses delegated user
sign-in with the `Item.Read.All` and `Item.Execute.All` scopes. It does not
accept service principals.

```powershell
python -m pip install -c requirements.lock -e '.[finance]'
$env:POWERBI_SEMANTIC_MODEL_ID = '00000000-0000-0000-0000-000000000000'
python -m workshop_lab finance load --source power-bi
python -m workshop_lab finance analyze summary --period 2026-Q2 --source power-bi
```

The app connects to `FABRIC_IQ_MCP_URL` (default
`https://fabriciq.svc.cloud.microsoft/v1/mcp/fabriciq`) and runs
`FINANCE_DAX_QUERY` (by default a `SELECTCOLUMNS` over `'Finance'`) through the
`ExecuteQuery` tool.

**Expected:** with the sample workbook imported, the same figures as Lab 8.
Citations change from cells to rows, such as `power-bi:<model-id>:row 12`.

**Exercise:** change the DAX query to filter one segment and confirm the
all-segments totals change.

```powershell
$env:FINANCE_DAX_QUERY = "EVALUATE FILTER(SELECTCOLUMNS('Finance', ""Scenario"", 'Finance'[Scenario], ""Period"", 'Finance'[Period], ""Segment"", 'Finance'[Segment], ""Account"", 'Finance'[Account], ""Amount"", 'Finance'[Amount], ""Currency"", 'Finance'[Currency]), [Segment] = ""Gas Trading"")"
python -m workshop_lab finance analyze summary --period 2026-Q2 --source power-bi
```

**Troubleshooting:**

- `Cannot map ExecuteQuery inputs (...)` lists the tool's input names. Set
  `FINANCE_MCP_ARGS` to a JSON object with the right names, for example
  `{"semanticModelId": "...", "daxQuery": "..."}`.
- `MCP server has no ExecuteQuery tool` lists the available tools. Set
  `FINANCE_MCP_TOOL` if your server names it differently.
- `Query result is missing columns` means the query does not return all six
  ledger columns. Column names such as `Finance[Amount]` are accepted.
- HTTP 401 or 403 means the sign-in, tenant setting or model permission is
  missing.

## 2. Retrieve context from a Foundry IQ knowledge base

**Objective:** add cited policy or commentary text alongside the figures.
**Prerequisites:** an Azure AI Search service with a Foundry IQ knowledge base
whose knowledge source is a custom search index built by an indexer and
skillset, as in [Lab 5](lab-5-optional.md), step 3 (for example, over finance
policy documents), and either the
**Search Index Data Reader** role on the search service for your sign-in or an
admin key for development. A role assigned on the knowledge base alone is not
enough.

```powershell
$env:KB_MCP_ENDPOINT = 'https://your-search.search.windows.net/knowledgebases/your-kb/mcp?api-version=2026-11-01-preview'
# Optional, development only; without a key, DefaultAzureCredential is used.
$env:AZURE_SEARCH_API_KEY = 'replace-locally'
python -m workshop_lab finance context "How should budget variances above 10% be explained?"
```

**Expected:** JSON with passages cited as `knowledge-base:1`,
`knowledge-base:2` and so on. The app's **Knowledge base** tab runs the same
search.

**Troubleshooting:** `Set KB_MCP_ENDPOINT` means the endpoint is missing. HTTP
401 or 403 means the key or role is wrong. If no passages come back, check the
knowledge base sources in the Foundry portal.

## 3. Give the agent the knowledge base

**Objective:** let the `finance-analyst` agent from Lab 8 retrieve knowledge
base passages while it writes the narrative.
**Prerequisites:** step 2 and Lab 8 step 4.

In the Foundry portal, create a project connection to the knowledge base MCP
endpoint (the Foundry IQ quickstart names it `knowledge-base-mcp`), then
publish a new agent version:

```powershell
$env:FINANCE_KB_CONNECTION = 'knowledge-base-mcp'
python -m workshop_lab finance agent-create
```

**Expected:** the new version reports `"knowledge_base": true` and has an MCP
tool limited to `knowledge_base_retrieve`.

**Troubleshooting:** `Agent creation failed: HttpResponseError` usually means
the connection name or a role is wrong.

## 4. Evaluate the agent

**Objective:** measure the agent's narratives against the evaluation cases and
see validation reject unsupported numbers.
**Prerequisites:** Lab 8 step 4.

```powershell
python -m workshop_lab finance evaluate --reviewer foundry --out artifacts\finance\evaluation-agent.json
```

**Expected:** exit code 0 and 4 of 4 cases passing. Every number in each
narrative matches a figure it cites.

**Exercise:** in the Foundry portal, edit the agent's instructions to ask for a
forecast of the next quarter, save a new version and run the evaluation again.
The validation rejects any forecast number because it is not a calculated
figure. Run `python -m workshop_lab finance agent-create` to restore the
original instructions as a new version.

**Troubleshooting:** `Agent call failed` means the project endpoint, agent name
(`FINANCE_AGENT_NAME`) or sign-in is wrong. Repeated validation failures mean
the agent's instructions need tightening.

## 5. Connect the local app to the deployed agent

**Objective:** publish the `finance-analyst` prompt agent to Foundry and run
the app on your machine.
**Prerequisites:** the [Azure deployment preparation](setup.md#optional-azure-deployment)
for agent-only provisioning; the finance and UI extras installed locally.

Your Entra sign-in needs **Foundry User** (formerly **Azure AI User**) on the project. Publish
the agent and connect the local app:

```powershell
azd deploy finance-agent
az login
$env:FOUNDRY_PROJECT_ENDPOINT = (azd env get-value FOUNDRY_PROJECT_ENDPOINT)
$env:FINANCE_AGENT_MODEL = (azd env get-value FINANCE_AGENT_MODEL)
$env:FINANCE_AGENT_NAME = 'finance-analyst'
python -m workshop_lab finance ui
```

**Expected:** the app opens at `http://127.0.0.1:8503` with **Narrative:
Foundry agent**. Sample workbooks load locally, and **Calculate** returns a
narrative from the deployed agent whose numbers match the figures it cites.

**Exercise:** run the step 4 evaluation from your machine against the deployed
agent. If you configured the knowledge-base tool in step 3, run
`python -m workshop_lab finance agent-create` again after `azd deploy` to
publish that configuration; the default azd definition has no knowledge-base
connection:

```powershell
$env:FOUNDRY_PROJECT_ENDPOINT = (azd env get-value FOUNDRY_PROJECT_ENDPOINT)
python -m workshop_lab finance evaluate --reviewer foundry --out artifacts\finance\evaluation-azure.json
```

**Troubleshooting:** HTTP 403 from the agent needs **Foundry User** on the
project. Check your tenant/account with `az login` and allow role assignments
to propagate. Power BI continues to use your delegated user sign-in locally.

## 6. Optional: host the UI in Azure

```powershell
python deploy\ui.py finance
```

**Expected:** the separate optional UI project prints a Container App URL.
It reads subscription, region, Foundry project ID and model deployment from
the root agent environment; its managed identity calls the same prompt agent.
It uses sample Excel workbooks. Power BI requires delegated user sign-in and
is not enabled for that managed identity.

## 7. Clean up

```powershell
azd down --purge
```

**Expected:** optional UI hosting is deleted first, then root agent resources.
Keep both projects' local `.azure` state until cleanup completes.

## References

- [Foundry IQ: connect a knowledge base to an agent](https://learn.microsoft.com/azure/foundry/agents/how-to/foundry-iq-connect)
- [Get started with the Fabric IQ MCP server](https://learn.microsoft.com/fabric/iq/connectors/fabric-iq-mcp)
- [Microsoft Foundry prompt agents](https://learn.microsoft.com/azure/foundry/agents/overview)
