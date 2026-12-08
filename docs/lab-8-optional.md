# Lab 8, optional: Power BI, Foundry IQ and a Foundry prompt agent

This lab connects the finance app from Lab 7 to Microsoft services through
configuration. Skip any part you don't have access to. The Excel source and the
**Rules** narrative from Lab 7 keep working without Azure or Power BI.

Three independent swaps are available:

| Swap | Setting | Service |
|---|---|---|
| Ledger source | `FINANCE_SOURCE=power-bi` or **Source: Power BI** | A Power BI semantic model queried with DAX through the Fabric IQ MCP server's `ExecuteQuery` tool |
| Context | `KB_MCP_ENDPOINT` | A Foundry IQ knowledge base MCP endpoint (`knowledge_base_retrieve` tool) |
| Narrative | `--reviewer foundry` or **Narrative: Foundry agent** | A Microsoft Foundry prompt agent named `finance-analyst` |

Missing settings, failed sign-in or service errors stop the command with an
error. Use only the fictional samples or data you are allowed to send to these
services. Model, search and capacity use may incur charges.

## 1. Load the ledger from Power BI

**Objective:** run the same analyses over a Power BI semantic model.
**Prerequisites:** Lab 7; a Power BI semantic model with a `Finance` table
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

**Expected:** with the sample workbook imported, the same figures as Lab 7.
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
- To use the earlier Power BI MCP server instead, set `FABRIC_IQ_MCP_URL` to
  `https://api.fabric.microsoft.com/v1/mcp/powerbi` and check its tool names.

## 2. Retrieve context from a Foundry IQ knowledge base

**Objective:** add cited policy or commentary text alongside the figures.
**Prerequisites:** an Azure AI Search service with a Foundry IQ knowledge base
(for example, one built over finance policy documents), and either the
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

## 3. Create the Foundry prompt agent

**Objective:** create a prompt agent that writes the narrative from calculated
figures.
**Prerequisites:** a Microsoft Foundry project with a model deployment and the
**Azure AI User** role; Azure CLI sign-in.

```powershell
$env:FOUNDRY_PROJECT_ENDPOINT = 'https://your-resource.services.ai.azure.com/api/projects/your-project'
$env:FINANCE_AGENT_MODEL = 'your-model-deployment'
python -m workshop_lab finance agent-create
```

**Expected:** `{"name": "finance-analyst", "version": "1", "knowledge_base":
false}`. Running it again creates a new version. The agent uses a JSON schema
response format with a summary and findings, and each finding lists the figure
IDs it relies on.

**Exercise:** give the agent the knowledge base as a tool. In the Foundry
portal, create a project connection to the knowledge base MCP endpoint (the
Foundry IQ quickstart names it `knowledge-base-mcp`), then:

```powershell
$env:FINANCE_KB_CONNECTION = 'knowledge-base-mcp'
python -m workshop_lab finance agent-create
```

The new version has an MCP tool limited to `knowledge_base_retrieve` and
reports `"knowledge_base": true`.

**Troubleshooting:** `Set FINANCE_AGENT_MODEL` or `Set FOUNDRY_PROJECT_ENDPOINT`
names the missing setting. `Agent creation failed: HttpResponseError` usually
means a role or deployment name is wrong.

## 4. Review figures with the agent

**Objective:** generate a narrative with the agent and see validation work.
**Prerequisites:** step 3.

```powershell
python -m workshop_lab finance analyze variance --period 2026-Q2 --reviewer foundry
python -m workshop_lab finance evaluate --reviewer foundry --out artifacts\finance\evaluation-agent.json
```

In the app, set **Narrative** to **Foundry agent** and select **Calculate**.

**Expected:** a narrative with `reviewer: "foundry-agent"` and the agent name.
Every number in it matches a figure it cites. If the agent states a number that
is not a calculated figure, cites an unknown figure ID or returns text that is
not JSON, the command stops with `Narrative failed validation: ...` and nothing
is saved.

**Exercise:** in the Foundry portal, edit the agent's instructions to ask for a
forecast of the next quarter, save a new version and run step 4 again. The
validation rejects any forecast number because it is not a calculated figure.

**Troubleshooting:** `Agent call failed` means the project endpoint, agent name
(`FINANCE_AGENT_NAME`) or sign-in is wrong. Repeated validation failures mean
the agent's instructions need tightening.

## 5. Deploy to Azure

**Objective:** run the finance analysis app as a Container App with the
`finance-analyst` prompt agent.
**Prerequisites:** the [Azure deployment preparation](setup.md#optional-azure-deployment)
with `DEPLOY_FINANCE=true`; the finance extra installed locally. To deploy only
this lab, set `DEPLOY_RESEARCH` and `DEPLOY_CONTRACTS` to `false` before
provisioning.

The deployed app reads the sample workbooks (`FINANCE_SOURCE=excel`). Its
managed identity has **Azure AI User** on the Foundry account. Deploy the app,
then create the prompt agent:

```powershell
azd deploy finance-ui
azd env set CREATE_PROMPT_AGENTS true
azd hooks run postdeploy
azd env get-value FINANCE_UI_URL
```

**Expected:** the hook prints the name and version of the `finance-analyst`
agent (and `contract-comparison` unless `DEPLOY_CONTRACTS=false`). In the app at
`FINANCE_UI_URL`, the sample workbooks load, and **Narrative: Foundry agent**
returns a narrative whose numbers match the figures it cites.

**Exercise:** run the step 4 evaluation from your machine against the deployed
agent:

```powershell
$env:FOUNDRY_PROJECT_ENDPOINT = (azd env get-value FOUNDRY_PROJECT_ENDPOINT)
python -m workshop_lab finance evaluate --reviewer foundry --out artifacts\finance\evaluation-azure.json
```

**Troubleshooting:** HTTP 403 from the agent means a role assignment hasn't
propagated yet; wait a few minutes. A UI that shows a placeholder page hasn't
been deployed yet; run `azd deploy finance-ui`. When you're done with every
deployed lab, run `azd down --purge`.

## Settings

| Setting | Default | Used by |
|---|---|---|
| `FINANCE_SOURCE` | `excel` | Ledger source: `excel` or `power-bi` |
| `FINANCE_WORKBOOK` | packaged sample | Excel source |
| `FINANCE_SHEET` | `Ledger` | Excel source |
| `FABRIC_IQ_MCP_URL` | `https://fabriciq.svc.cloud.microsoft/v1/mcp/fabriciq` | Power BI source |
| `POWERBI_SEMANTIC_MODEL_ID` | none | Power BI source |
| `FINANCE_DAX_QUERY` | `SELECTCOLUMNS` over `'Finance'` | Power BI source |
| `FINANCE_MCP_TOOL` | `ExecuteQuery` | Power BI source |
| `FINANCE_MCP_ARGS` | none | Power BI source input overrides (JSON) |
| `KB_MCP_ENDPOINT` | none | Foundry IQ context and agent tool |
| `AZURE_SEARCH_API_KEY` | none | Foundry IQ context (development only) |
| `FOUNDRY_PROJECT_ENDPOINT` | none | Prompt agent |
| `FINANCE_AGENT_MODEL` | none | Prompt agent |
| `FINANCE_AGENT_NAME` | `finance-analyst` | Prompt agent |
| `FINANCE_KB_CONNECTION` | none | Prompt agent knowledge base tool |

## References

- [Foundry IQ: connect a knowledge base to an agent](https://learn.microsoft.com/azure/foundry/agents/how-to/foundry-iq-connect)
- [Get started with the Fabric IQ MCP server](https://learn.microsoft.com/fabric/iq/connectors/fabric-iq-mcp)
- [Microsoft Foundry prompt agents](https://learn.microsoft.com/azure/foundry/agents/overview)
