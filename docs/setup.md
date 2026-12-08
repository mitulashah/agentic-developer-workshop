# Setup

Install the research agent, configure a model and run a smoke test. Sample data
is synthetic.

## 1. Install

**Prerequisites:** Git, PowerShell and Python 3.11 to 3.14 (3.12 recommended).

```powershell
git clone https://github.com/mitulashah/agentic-developer-workshop.git
Set-Location agentic-developer-workshop
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e '.[dev,ui,research]'
Copy-Item .env.example .env
```

The optional labs need their own extras; install them at the start of
[Lab 5](lab-5-optional.md) and [Lab 7](lab-7-optional.md).

**Troubleshooting:** if activation is blocked, run `.\.venv\Scripts\python.exe`
in place of `python`.

## 2. Configure the model

**Prerequisites:** a deployed model that supports tool calling and structured
output, its endpoint and an API key. Add them to `.env`:

```dotenv
LLM_ENDPOINT=https://your-resource.openai.azure.com/openai/v1/
LLM_MODEL=your-deployment-name
LLM_API_KEY=replace-with-your-key
```

```powershell
python -m workshop_lab research preflight
```

**Expected:** preflight reports that the settings are complete. Model calls may
incur charges.

**Troubleshooting:** the endpoint must end in `/openai/v1/`. Do not use a Foundry
project URL or add `chat/completions`. Check the deployment name, tool and
structured output support, permissions and quota. Keep API keys in `.env`; never
commit them.

## 3. Smoke test

```powershell
python -m workshop_lab research status
python -m workshop_lab research search snowflake "gas" --limit 3
python -m workshop_lab research ask "Summarize Gulf gas positions with weather context; cite evidence and identify freshness limits."
```

**Expected:** `status` lists each source with its mode and availability,
`search` returns cited evidence without calling the model, and `ask` returns an
answer with evidence IDs, source status and tool activity.

## Optional: connect a live source

Every source runs in simulated mode by default. To switch one, set
`RESEARCH_<SOURCE>_MODE=live` and add its settings to `.env`:

| Source | Settings |
|---|---|
| `snowflake` | `RESEARCH_SNOWFLAKE_ACCOUNT`, `_USER`, `_PASSWORD`, `_WAREHOUSE`, `_DATABASE`, `_SCHEMA`, `_ROLE` (each with the full `RESEARCH_SNOWFLAKE` prefix). Install with `pip install -e '.[snowflake]'`. Reads the view `RESEARCH_ANALYTICS` with columns `id`, `observed_at`, `text`, `units`. |
| `rightangle` | `RESEARCH_RIGHTANGLE_ENDPOINT`, `RESEARCH_RIGHTANGLE_TOKEN`. The HTTPS endpoint returns `{"records": [...]}`; each record has `id`, timezone-aware `observed_at`, `text`, `units` and optional `record`. |
| `weather` | `RESEARCH_WEATHER_LATITUDE`, `RESEARCH_WEATHER_LONGITUDE`. Uses the public Open-Meteo forecast. |
| `financials` | `RESEARCH_FINANCIALS_CIK`, `RESEARCH_FINANCIALS_USER_AGENT` (organization and contact email). Uses SEC company filings. |
| `ercot` | Live mode is not available. |

To try the public weather source:

```powershell
$env:RESEARCH_WEATHER_MODE = 'live'
$env:RESEARCH_WEATHER_LATITUDE = '29.76'
$env:RESEARCH_WEATHER_LONGITUDE = '-95.37'
python -m workshop_lab research search weather "temperature" --limit 1
Remove-Item Env:\RESEARCH_WEATHER_MODE, Env:\RESEARCH_WEATHER_LATITUDE, Env:\RESEARCH_WEATHER_LONGITUDE
```

**Expected:** one live weather observation for Houston. `research status` checks
settings only; it does not test the connection. Set the mode back to
`simulated` for the labs.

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

Choose before you provision. Each lab has a switch; set the one for the lab you
are deploying to `true` and the others to `false`:

| Lab | Switches |
|---|---|
| 4, research | `DEPLOY_RESEARCH=true`, `DEPLOY_CONTRACTS=false`, `DEPLOY_FINANCE=false` |
| 6, contracts | `DEPLOY_RESEARCH=false`, `DEPLOY_CONTRACTS=true`, `DEPLOY_FINANCE=false` |
| 8, finance | `DEPLOY_RESEARCH=false`, `DEPLOY_CONTRACTS=false`, `DEPLOY_FINANCE=true` |

For example, for Lab 4:

```powershell
azd env set DEPLOY_RESEARCH true
azd env set DEPLOY_CONTRACTS false
azd env set DEPLOY_FINANCE false
```

To add another lab later, set its switch to `true`, provision again, then deploy
that lab's app. Apps you already deployed keep their current version.

Content Understanding (Lab 6) is available in a subset of regions. If your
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
registry, Log Analytics, Application Insights, a managed identity and one
Container App per enabled lab. `azd env get-values` then includes
`FOUNDRY_PROJECT_ENDPOINT`, `LLM_ENDPOINT` and a `*_UI_URL` for each enabled lab.

### Set the research model key

For Lab 4, copy the key from the Foundry account (**Keys and Endpoint** in the
Azure portal), then:

```powershell
azd env set LLM_API_KEY '<key>'
azd provision apps
```

Without a key, the research UI still shows sources, documents and evaluations,
but agent actions are disabled. If the account has local authentication
disabled, set `LLM_ENDPOINT_OVERRIDE` and `LLM_API_KEY` to another v1 endpoint
that serves a `gpt-4.1-mini` deployment, then provision again.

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
