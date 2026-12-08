# Setup

This guide installs the research agent, checks its data sources, configures a
model and runs the local checks. Sample data is synthetic.

## 1. Install the environment

**Prerequisites:** repository checkout, PowerShell, Python 3.11 to 3.14 (3.12
recommended) and access to a Python package feed.

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e '.[dev,ui,research]'
Copy-Item .env.example .env
python -m workshop_lab research --help
python -m workshop_lab research status --state-dir artifacts\research
```

**Expected:** command help and a list of sources with their availability. No
model call is made. The `research` extra installs `pypdf`; the `ui` extra
installs Streamlit.

**Troubleshooting:** if activation fails, run `.\.venv\Scripts\python.exe` in
place of `python`. If installation fails, note your Python version and the error
message.

## 2. Search the data sources

**Prerequisites:** installed environment. Every source runs in simulated mode by
default. These `.env` settings make that explicit:

```dotenv
RESEARCH_RESEARCH_MODE=simulated
RESEARCH_SNOWFLAKE_MODE=simulated
RESEARCH_RIGHTANGLE_MODE=simulated
RESEARCH_WEATHER_MODE=simulated
RESEARCH_FINANCIALS_MODE=simulated
RESEARCH_ERCOT_MODE=simulated
```

```powershell
python -m workshop_lab research status
python -m workshop_lab research search research "gas" --limit 3
python -m workshop_lab research search snowflake "gas" --limit 3
python -m workshop_lab research search rightangle "gas" --limit 3
python -m workshop_lab research search weather "Houston" --limit 3
python -m workshop_lab research search financials "energy" --limit 3
python -m workshop_lab research search ercot "demand" --limit 3
```

**Expected:** each result shows its source, provider, mode, observation date,
citation and units. The `research` library is empty until you ingest a PDF, so
its first search returns nothing. Search does not need model credentials.

**Exercise:** for each source, note one observation date, retrieval date,
citation and unit.

**Troubleshooting:** if a search returns nothing, try another term that appears
in the source. `--limit` accepts 1 to 10, and queries can be up to 1,000
characters. Search matches words, not meaning.

## 3. Configure the model

**Prerequisites:** a deployed model that supports tool calling and structured
output, its endpoint and an API key.

```dotenv
LLM_ENDPOINT=https://your-resource.openai.azure.com/openai/v1/
LLM_MODEL=your-deployment-name
LLM_API_KEY=replace-with-your-key
```

```powershell
python -m workshop_lab research preflight
python -m workshop_lab research ask "Summarize Gulf gas positions with weather context; cite evidence and identify freshness limits."
```

**Expected:** preflight reports whether the settings are complete. `ask` returns
an answer with evidence IDs, source status and tool activity. Missing or failed
configuration stops the command with an error.

**Troubleshooting:** the endpoint must end in `/openai/v1/`. Do not use a Foundry
project URL or add `chat/completions`. Check the deployment name, tool and
structured output support, permissions and quota. Keep API keys in `.env`; never
commit them.

## 4. Ingest a PDF

**Prerequisites:** a public, text-based PDF saved as
`artifacts\research\public-report.pdf`.

```powershell
python -m workshop_lab research ingest artifacts\research\public-report.pdf
python -m workshop_lab research search research "natural gas" --limit 3
```

**Expected:** ingestion reports the indexed content. Matching results carry
`document://<hash>/<filename>#page=N&chunk=N` citations with the original page
numbers. Use a search term that appears in your PDF. The index is stored in
`documents.sqlite`.

**Exercise:** open each cited page in the original PDF and compare the text.
Note any missing tables or symbols.

**Troubleshooting:** encrypted, damaged or scanned (image-only) PDFs may return
no text; there is no OCR. Limits are 20 MiB, 500 pages and 2,000 text chunks.
The document timestamp is the ingestion time, not the publication date.

## 5. Connect a live source

**Prerequisites:** access to the source and its settings in `.env`. Switch one
source at a time.

```powershell
python -m pip install -e '.[snowflake]'
$env:RESEARCH_SNOWFLAKE_MODE = 'live'
python -m workshop_lab research status
python -m workshop_lab research search snowflake "gas" --limit 3
Remove-Item Env:\RESEARCH_SNOWFLAKE_MODE
```

**Expected:** live results from the configured source, or an error that names the
missing setting or failed call. Set `RESEARCH_<SOURCE>_MODE=live` for a source
and add its settings:

| Source | Settings |
|---|---|
| `research` | Local PDF index. Ingest a PDF first. |
| `snowflake` | `RESEARCH_SNOWFLAKE_ACCOUNT`, `_USER`, `_PASSWORD`, `_WAREHOUSE`, `_DATABASE`, `_SCHEMA`, `_ROLE` (each with the full `RESEARCH_SNOWFLAKE` prefix). Reads the view `RESEARCH_ANALYTICS` with columns `id`, `observed_at`, `text`, `units`. |
| `rightangle` | `RESEARCH_RIGHTANGLE_ENDPOINT`, `RESEARCH_RIGHTANGLE_TOKEN`. The HTTPS endpoint returns `{"records": [...]}`; each record has `id`, timezone-aware `observed_at`, `text`, `units` and optional `record`. |
| `weather` | `RESEARCH_WEATHER_LATITUDE`, `RESEARCH_WEATHER_LONGITUDE`. Uses the public Open-Meteo forecast for current temperature, precipitation and wind at that location, in UTC. |
| `financials` | `RESEARCH_FINANCIALS_CIK`, `RESEARCH_FINANCIALS_USER_AGENT` (organization and contact email). Uses the SEC companyfacts endpoint; the observation date is the filing date. |
| `ercot` | Live mode is not available and returns an error. Use simulated mode. |

`research status` checks settings only; it does not test the network connection.

To try the public weather source:

```powershell
$env:RESEARCH_WEATHER_MODE = 'live'
$env:RESEARCH_WEATHER_LATITUDE = '29.76'
$env:RESEARCH_WEATHER_LONGITUDE = '-95.37'
python -m workshop_lab research search weather "temperature" --limit 1
Remove-Item Env:\RESEARCH_WEATHER_MODE, Env:\RESEARCH_WEATHER_LATITUDE, Env:\RESEARCH_WEATHER_LONGITUDE
```

**Expected:** one live weather observation for Houston.

**Troubleshooting:** installing the Snowflake extra adds the connector only; you
still need an account and credentials. Set the mode back to `simulated` for the
labs.

## 6. Run evaluations and open the UI

**Prerequisites:** sections 1 and 2 complete. The `--live` evaluation needs the
model settings from section 3.

```powershell
python -m workshop_lab research evaluate --out artifacts\research\baseline.json
python -m workshop_lab research evaluate --live --out artifacts\research\live.json
python -m workshop_lab research ui --state-dir artifacts\research
```

**Expected:** the default evaluation runs local checks without a model. `--live`
calls the model and reports any failure. The UI opens in your browser.

**Troubleshooting:** skip the `--live` command if you have no model settings.
See [UI](ui.md) and [Lab 4](lab-4-optional.md) for the interface and hosting.
Research files are written under `artifacts\research`.

## Optional: contract comparison

```powershell
python -m pip install -c requirements.lock -e '.[contracts]'
python -m workshop_lab contracts evaluate
```

**Expected:** 4 of 4 cases pass with local extraction. Azure settings for
[Lab 6](lab-6-optional.md) are listed, commented out, in `.env.example`.

## Optional: finance analysis

```powershell
python -m pip install -c requirements.lock -e '.[finance]'
python -m workshop_lab finance evaluate
```

**Expected:** 4 of 4 cases pass with the sample workbooks. Power BI, Foundry IQ
and Foundry agent settings for [Lab 8](lab-8-optional.md) are listed, commented
out, in `.env.example`.

## Optional: Azure deployment

Labs 4, 6 and 8 end with a step that deploys that lab to Azure. They share one
`azure.yaml` and one azd environment. Do this preparation once.

**Prerequisites:** an Azure subscription where you can create resource groups
and assign roles (**Owner**, or **Contributor** plus
**User Access Administrator**); Azure Developer CLI 1.27.1 or later; Azure CLI
with Bicep. Docker isn't required; images are built in Azure. Deploying creates
billable resources.

### Prepare azd

```powershell
azd version
azd auth login
azd ext install azure.ai.agents
azd env new lab
azd env set AZURE_LOCATION eastus2
```

**Expected:** `azd env list` shows `lab` as the default environment.

### Choose the labs to deploy

Each lab's resources have a switch. All three default to `true`; turn off the
ones you don't need:

```powershell
azd env set DEPLOY_RESEARCH true
azd env set DEPLOY_CONTRACTS true
azd env set DEPLOY_FINANCE false
```

Content Understanding is available in a subset of regions. If your
`AZURE_LOCATION` doesn't support it, put the extraction resources in a
supported region:

```powershell
azd env set AI_SERVICES_LOCATION westus
```

To use the extraction resources from your own machine, give your account access:

```powershell
azd env set AZURE_PRINCIPAL_ID (az ad signed-in-user show --query id -o tsv)
```

### Provision

Preview each layer, then provision both:

```powershell
azd provision foundry --preview
azd provision apps --preview
azd provision
```

**Expected:** the `foundry` layer creates `rg-lab-foundry` with a Foundry
account, project, `gpt-4.1-mini` deployment, registry and Application Insights.
The `apps` layer creates `rg-lab-apps` with a Container Apps environment,
registry, Log Analytics, Application Insights, a user-assigned managed identity
and one Container App per enabled lab. With `DEPLOY_CONTRACTS=true` it also
creates `di-lab-*` and `cu-lab-*` extraction resources. `azd env get-values`
then includes `FOUNDRY_PROJECT_ENDPOINT`, `LLM_ENDPOINT` and a `*_UI_URL` for
each enabled lab.

### Set the research model key

The research agent calls the model with an API key. Copy the key from the
Foundry account (**Keys and Endpoint** in the Azure portal), then:

```powershell
azd env set LLM_API_KEY '<key>'
azd provision apps
```

Without a key, the research UI still shows sources, documents and evaluations,
but agent actions are disabled. If the account has local authentication
disabled, point the research agent at another v1 endpoint that serves a
`gpt-4.1-mini` deployment: set `LLM_ENDPOINT_OVERRIDE` and `LLM_API_KEY`, then
provision again.

### Troubleshooting

- `AuthorizationFailed` on a role assignment means your account can't assign
  roles; ask for **User Access Administrator**.
- A quota error on `gpt-4.1-mini` means the region lacks capacity; create a new
  environment with another `AZURE_LOCATION`.
- A Content Understanding location error means `AI_SERVICES_LOCATION` is
  unsupported.
- If azd reports that a newer version is required, update it. Run
  `azd ext upgrade azure.ai.agents` if the extension is already installed.

### Clean up

```powershell
azd down --purge
```

**Expected:** both resource groups are deleted and the Foundry and Azure AI
accounts are purged so their names can be reused.