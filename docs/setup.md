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
[Lab 6](lab-6-optional.md) and [Lab 8](lab-8-optional.md). [Lab 5](lab-5-optional.md)
installs the extras for Document Intelligence, Content Understanding, Azure AI
Search memory and Foundry IQ.

**Troubleshooting:** if activation is blocked, run `.\.venv\Scripts\python.exe`
in place of `python`.

## 2. Configure the model

**Prerequisites:** a deployed model that supports tool calling and structured
output, its endpoint, and either an API key or Entra ID access. The agent uses
the API key by default. Add the settings to `.env`:

```dotenv
LLM_ENDPOINT=https://your-resource.openai.azure.com/openai/v1/
LLM_MODEL=your-deployment-name
LLM_API_KEY=replace-with-your-key
```

To use Entra ID instead of a key:

1. Ask for the **Azure AI User** (Foundry User) or **Cognitive Services OpenAI
   User** role for your account on the Azure OpenAI or Foundry resource.
2. Sign in: `az login` (add `--tenant <tenant-id>` if you have several tenants).
3. Remove `LLM_API_KEY` from `.env` and set `LLM_AUTH=entra`:

   ```dotenv
   LLM_ENDPOINT=https://your-resource.openai.azure.com/openai/v1/
   LLM_MODEL=your-deployment-name
   LLM_AUTH=entra
   ```

The agent then signs in with `DefaultAzureCredential`, which uses your Azure CLI
sign-in locally (or `AZURE_CLIENT_ID`/`AZURE_TENANT_ID`/`AZURE_CLIENT_SECRET`
when set) and a managed identity in Azure. It requests tokens for the scope
`https://ai.azure.com/.default` and sends them as bearer tokens to your
`https` endpoint. Setting both `LLM_API_KEY` and `LLM_AUTH=entra` is an error,
and a failed sign-in stops the call; the agent never switches between key and
Entra ID on its own.

`LLM_ENDPOINT` can also be a gateway in front of the model, such as Azure API
Management, if it exposes the same `/v1/` API. Use `https`
(`http` works only for `localhost`). By default the key is sent as
`Authorization: Bearer <key>`. If your gateway expects the key in another
header, name it:

```dotenv
LLM_ENDPOINT=https://your-apim.azure-api.net/openai/v1/
LLM_API_KEY=replace-with-your-subscription-key
LLM_API_KEY_HEADER=Ocp-Apim-Subscription-Key
```

With `LLM_AUTH=entra`, the gateway receives your Entra token, so use only a
gateway you trust and configure it to accept the
`https://ai.azure.com/.default` token.

By default the agent calls `/v1/chat/completions`. Some reasoning models, such
as `gpt-6.1-sol`, reject tool calls there; switch to the Responses API
(`/v1/responses`) at the same endpoint and auth. You can also set the reasoning
effort; supported values depend on the model:

```dotenv
LLM_API=responses
LLM_REASONING_EFFORT=low
```

The agent uses only the API you choose and never switches on failure.

```powershell
python -m workshop_lab research preflight
```

**Expected:** preflight reports that the settings are complete. Model calls may
incur charges.

**Troubleshooting:** the endpoint must end in `/openai/v1/`. Do not use a Foundry
project URL or add `chat/completions`. Check the deployment name, tool and
structured output support, permissions and quota. Keep API keys in `.env`; never
commit them. With `LLM_AUTH=entra`, an "Entra ID sign-in" error means `az login`
is needed or the role assignment is missing (it can take a few minutes to apply).

### Model call errors

When a model call fails, `ask`, the UI and live evaluations report the error
type, the endpoint host and a fix. Keys and tokens are never shown, and no
answer is produced or saved.

| Error starts with | Meaning | Fix |
| --- | --- | --- |
| `Authentication failed: ... HTTP 401/403` | The endpoint or gateway rejected the key or token. | Check `LLM_API_KEY`, or set `LLM_API_KEY_HEADER` if the gateway expects another header. With Entra, assign **Azure AI User** on the model resource. |
| `Authentication failed: Entra ID sign-in` | `DefaultAzureCredential` could not get a token. | Run `az login` (add `--tenant` if needed) or check the managed identity. |
| `HTTP error: ... HTTP 400` mentioning `reasoning_effort` or `/v1/responses` | The model doesn't support tools with reasoning on Chat Completions. | Set `LLM_API=responses`, or `LLM_REASONING_EFFORT=none` if the model supports it. |
| `HTTP error: ... HTTP <code>` | The endpoint returned an error; a short response excerpt is shown. | 404: check the `/v1/` URL and `LLM_MODEL`. 429: wait or raise quota. 5xx: retry later or check the gateway. Redirects are not followed. |
| `Network error: DNS lookup failure` | The host name could not be resolved. | Check the `LLM_ENDPOINT` host and your DNS, VPN or private endpoint. |
| `Network error: TLS failure` | The certificate was rejected. | Check the endpoint certificate or proxy; set `SSL_CERT_FILE` for a corporate CA. |
| `Network error: connection failure` or `timeout` | The endpoint is unreachable or didn't respond. | Check firewall, proxy and network access, then retry. |
| `Unknown model inference failure` | Any other failure; the exception types are listed. | Run `python -m workshop_lab research preflight` and check the settings above. |

If `ask` reports `Each evidence citation must appear inline ... not cited inline: <ids>`,
the model's answer still lacked those inline citations after one corrective retry.
Ask again; if it repeats, try another model deployment.

## 3. Smoke test

```powershell
python -m workshop_lab research status
python -m workshop_lab research search snowflake "gas" --limit 3
python -m workshop_lab research ask "How does the latest Houston weather affect demand on the Gulf gas book?"
```

**Expected:** `status` lists each source with its mode and availability,
`search` returns cited evidence without calling the model, and `ask` returns an
answer with evidence IDs, source status and tool activity.

## Optional: connect a live source

Every source runs on sample data by default. When you're ready to connect
Snowflake, RightAngle, weather, financials or ERCOT (mock API first, then the
ERCOT Public API and optional ercot.com search), follow
[Lab 1, step 5](lab-1.md#5-graduate-to-live-sources).

## Optional: Azure deployment

Labs 4, 7 and 9 end with a step that deploys that lab to Azure. They share one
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

Content Understanding (Lab 7) is available in a subset of regions. If your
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

### Research model authentication

Deployed, the research agent uses Entra ID unless you set `LLM_API_KEY` before
provisioning. Provisioning then sets `LLM_AUTH=entra` for both deployed copies:

| Deployed copy | Identity it signs in as | Model access |
|---|---|---|
| Research UI (Container App) | The apps managed identity (`APPS_IDENTITY_CLIENT_ID`) | Provisioning grants **Azure AI User** on the Foundry account. |
| Research agent (Foundry hosted agent) | The Entra agent identity Foundry creates for the agent | Foundry grants model access through the project; see [Lab 4, step 4](lab-4-optional.md#4-deploy-to-azure) if calls are refused. |

To use a key instead, copy it from the Foundry account
(**Keys and Endpoint** in the Azure portal), then:

```powershell
azd env set LLM_API_KEY '<key>'
azd provision apps
```

To use another v1 endpoint, such as a gateway, that serves a `gpt-4.1-mini`
deployment, set `LLM_ENDPOINT_OVERRIDE` and either `LLM_API_KEY` (plus
`LLM_API_KEY_HEADER` if the gateway needs it), or grant the apps managed
identity (`APPS_IDENTITY_CLIENT_ID`) a model-user role on that resource yourself,
then provision again.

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
