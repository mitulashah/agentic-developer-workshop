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
python -m pip install -c requirements.lock -e '.[dev,ui,research]'
Copy-Item .env.example .env
```

The optional labs need their own extras; install them at the start of
[Lab 6](lab-6-optional.md) and [Lab 8](lab-8-optional.md). [Lab 5](lab-5-optional.md)
installs the extras for Document Intelligence, Content Understanding, Azure AI
Search memory and Foundry IQ.

**Troubleshooting:** if activation is blocked, run `.\.venv\Scripts\python.exe`
in place of `python`. Always install with `-c requirements.lock`, so every lab
gets package versions that work together. If pip reports a dependency conflict
such as `azure-ai-evaluation ... requires pandas<3.0.0`, update your checkout
with `git pull`, then repair the environment and check it:

```powershell
python -m pip install -c requirements.lock -e '.[dev,ui,research,evaluation]'
python -m pip check
```

**Expected:** `No broken requirements found.`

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
`https://ai.azure.com/.default` by default and sends them as bearer tokens to your
`https` endpoint. Setting both `LLM_API_KEY` and `LLM_AUTH=entra` is an error,
and a failed sign-in stops the call; the agent never switches between key and
Entra ID on its own.

If your model endpoint requires a different token scope, set `LLM_ENTRA_SCOPE`
to that single scope. For example:

```dotenv
LLM_ENTRA_SCOPE=https://cognitiveservices.azure.com/.default
```

An unset or blank value keeps the default. This setting is used only with
`LLM_AUTH=entra` and does not change the API key or API selection.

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
gateway you trust and set `LLM_ENTRA_SCOPE` to the scope it accepts if different
from the default.

By default the agent calls `/v1/chat/completions`. Some reasoning models, such
as `gpt-6.1-sol`, reject tool calls there; switch to the Responses API
(`/v1/responses`) at the same endpoint and auth. You can also set the reasoning
effort; supported values depend on the model:

```dotenv
LLM_API=responses
LLM_REASONING_EFFORT=low
```

The agent uses only the API you choose and never switches on failure.

The optional Lab 3 judge (`research evaluate --judge llm`) always uses Chat
Completions. If your model is a reasoning model that rejects `max_tokens`, also
set:

```dotenv
LLM_REASONING_MODEL=true
```

When `LLM_REASONING_EFFORT` is set, the judge already treats the model as a
reasoning model; set `LLM_REASONING_MODEL=false` to override that.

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
| `Blocked by provider content filter` | The provider's content safety policy refused the request (HTTP 400, `content_filter`) or withheld the response (`finish_reason content_filter`). | Nothing to fix in your settings; rephrase your own question if it was unintended. Evaluations report such cases as not scored. |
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

The optional labs publish agents to Foundry and run their UIs on your machine.
They share one root `azure.yaml` and azd environment. Do this preparation once.
The root project has no UI services: even `azd up` or `azd deploy` deploys
agents only. Azure UI hosting is a separate optional step.

**Prerequisites:** Azure Developer CLI 1.37.0 or later, the `azure.ai.agents`
extension 1.3.0 or later, and Azure CLI with Bicep. Docker isn't required;
images are built in Azure. Creating a new project needs an Azure subscription
where you can create resource groups and assign roles (**Owner**, or
**Contributor** plus **User Access Administrator**). For Lab 4 with an existing
project, use the alternative below instead. Builds and hosted agents incur charges.

### Prepare azd

```powershell
azd version
azd auth login
azd ext install azure.ai.agents
az login
azd env new lab
azd env set AZURE_LOCATION eastus2
```

**Expected:** `azd env list` shows `lab` as the default environment.

### Use an existing Foundry project

For Lab 4, use this alternative **instead of** the agent/extraction selection
and Provision sections below. It runs neither the `foundry` nor the `apps`
layer. Do not run `azd up`, `azd provision`, or `azd ai agent init` on this path.

You need a Foundry project that supports hosted agents, a model deployment
supporting tool calling and structured output, and an **existing Azure Container
Registry connected to the project**. If no registry is available, stop: remote
builds cannot create one during `azd deploy`. Ask your administrator for a
configured registry before continuing.

| Who | Required access |
|---|---|
| You | **Foundry Project Manager** on the existing project. |
| You, for the remote image build | **Container Registry Tasks Contributor** on the registry; for an ABAC-enabled registry, **Contributor** or **Owner** as described in the [registry guide](https://learn.microsoft.com/azure/foundry/agents/how-to/deploy-hosted-agent-private-azure-container-registry). **AcrPush** alone does not permit remote builds. |
| Project managed identity | **AcrPull** on the registry, or **Container Registry Repository Reader** for an ABAC-enabled registry; **Foundry User** on the Foundry account for project model access. |
| Administrator granting missing roles | **Owner** or **Role Based Access Control Administrator** at the account/registry scope receiving the assignment. Project-scoped Project Manager cannot grant roles on the parent account or registry. |
| Participants calling the agent | **Foundry User** on the project. |

The registry must allow ARM-token authentication and be reachable by the build
and Foundry runtime. Have the administrator check its connection and project
identity permissions using the [registry guide](https://learn.microsoft.com/azure/foundry/agents/how-to/deploy-hosted-agent-private-azure-container-registry).
The agent identity's separate account-level model grant happens in Lab 4.

Copy these values from your existing resources:

1. In the [Foundry portal](https://ai.azure.com), open **Manage > Project
   details** and copy the project's **Resource ID** and **project endpoint**.
   The ID ends in `/accounts/<account>/projects/<project>`; this is not a
   hub-based project. The Azure portal resource's **Properties** also shows its ID.
2. In **Models + endpoints**, open your deployed model. Copy its **deployment
   name**, not its model/catalog name, and the OpenAI endpoint. Use the
   `/openai/v1/` base URL from [model setup](#2-configure-the-model), not the
   project endpoint.
3. In the Azure portal, open the existing registry. Copy **Login server** from
   **Overview** and **Resource ID** from **Properties**.

Create a separate local azd environment and replace every placeholder:

```powershell
azd env new lab-existing
azd env set AZURE_SUBSCRIPTION_ID '<subscription-id>'
azd env set AZURE_LOCATION '<project-region>'
azd env set AZURE_AI_PROJECT_ID '/subscriptions/<subscription-id>/resourceGroups/<resource-group>/providers/Microsoft.CognitiveServices/accounts/<account>/projects/<project>'
azd env set AZURE_AI_MODEL_DEPLOYMENT_NAME '<existing-deployment-name>'
azd env set FOUNDRY_PROJECT_ENDPOINT 'https://<account>.services.ai.azure.com/api/projects/<project>'
azd env set AZURE_CONTAINER_REGISTRY_ENDPOINT '<registry>.azurecr.io'
azd env set AZURE_CONTAINER_REGISTRY_RESOURCE_ID '/subscriptions/<subscription-id>/resourceGroups/<registry-resource-group>/providers/Microsoft.ContainerRegistry/registries/<registry>'
azd env set LLM_ENDPOINT 'https://<account>.openai.azure.com/openai/v1/'
azd env set LLM_MODEL (azd env get-value AZURE_AI_MODEL_DEPLOYMENT_NAME)
azd env set LLM_AUTH entra
azd env set FOUNDRY_AGENT_NAME research-agent
azd ai agent doctor --local-only
azd deploy research-agent --preview --no-prompt
```

Use the copied endpoints if their hostnames differ from the examples. The
project/registry values select the extension's existing resources; `LLM_*`
configures the agent's model calls. These values replace the common settings
normally output by the `apps` layer. Only variables declared in the research
service's `env` mapping are forwarded to its container.

**Expected:** local diagnostics validate the settings, and preview describes the
agent changes without building or deploying. The targeted deploy in
[Lab 4, step 4](lab-4-optional.md#4-deploy-to-azure) builds an image in the existing
registry and creates the hosted agent, version and agent identity. It does not
create a resource group, Foundry account/project, model deployment, registry,
Application Insights, extraction service or UI. The `ai-project` service's model
declarations apply during provisioning, not `azd deploy research-agent`, so your
existing model deployments are not changed. Existing monitoring stays as configured.

Check **Agents** in the project before deploying: `research-agent` must be a new
workshop agent or one you intend to update, not another team's agent. Continue
at Lab 4's deployment and identity-role commands; skip the Provision section
below. For cleanup, use [agent-only deletion](#clean-up), not `azd down`.

### Choose the agent and optional extraction

Use the targeted deploy command for your lab after provisioning:

| Lab | Agent deployment |
|---|---|
| 4, research | `azd deploy research-agent` |
| 6 and 7, contracts | `azd deploy contracts-agent` |
| 8 and 9, finance | `azd deploy finance-agent` |

By default no extraction resources are provisioned. For Lab 7's optional
Document Intelligence and Content Understanding resources, enable:

```powershell
azd env set DEPLOY_CONTRACTS true
```

This switch provisions extraction, not a UI. Leave it unset or `false` for
agent-only research or finance. Re-provision when enabling extraction later.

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
The `apps` layer publishes common endpoint settings and, only with
`DEPLOY_CONTRACTS=true`, creates `rg-lab-extraction` and the extraction
resources with access for `AZURE_PRINCIPAL_ID`. It does not create UI
infrastructure. `azd env get-value FOUNDRY_PROJECT_ENDPOINT` returns the project
endpoint; `azd env get-value LLM_ENDPOINT` returns the model endpoint.

Publishing agents requires **Foundry Project Manager** on the project.
Participants invoking them from local UIs need **Foundry User** (formerly **Azure AI User**) on the
project; extraction additionally needs **Cognitive Services User** on each
extraction resource. The local apps use `DefaultAzureCredential` with your
`az login` sign-in.

### Research model authentication

The deployed research agent uses `LLM_AUTH=entra` by default. Local UI clients
in hosted mode need only the project endpoint, agent name and participant
sign-in, not model credentials.

| Deployed copy | Identity it signs in as | Model access |
|---|---|---|
| Local research UI / CLI | Participant's Entra sign-in | **Foundry User** on the project permits agent invocation. |
| Research agent (Foundry hosted agent) | Foundry agent identity | **Foundry User** on the Foundry account permits model calls. |
| Optional Azure UI | UI managed identity | Optional UI provisioning grants **Foundry User** on the Foundry account. |

To use a key instead, copy it from the Foundry account
(**Keys and Endpoint** in the Azure portal), then:

```powershell
azd env set LLM_API_KEY '<key>'
azd env set LLM_AUTH key
azd deploy research-agent
```

To use another v1 endpoint, such as a gateway, that serves a `gpt-4.1-mini`
deployment, set `LLM_ENDPOINT_OVERRIDE` and either `LLM_AUTH=key` with
`LLM_API_KEY` (plus `LLM_API_KEY_HEADER` if needed), or `LLM_AUTH=entra` with
model access for the hosted agent identity. Set `LLM_ENTRA_SCOPE` in the azd
environment if that endpoint requires a different token scope:

```powershell
azd env set LLM_ENTRA_SCOPE 'https://cognitiveservices.azure.com/.default'
```

For a workshop-provisioned project, provision `apps` again and deploy
`research-agent`. For the existing-project alternative, set `LLM_ENDPOINT`
directly instead of `LLM_ENDPOINT_OVERRIDE` and deploy without provisioning.
Never copy server model keys into UI settings.

### Optional Azure UI hosting

The normal lab does not need this. From the repository root, choose one:

```powershell
python deploy\ui.py research
python deploy\ui.py contracts
python deploy\ui.py finance
```

Each command uses the separate `optional\ui\azure.yaml` project, enables only
that UI's `DEPLOY_*_UI` flag (all default to `false`), provisions its
infrastructure and deploys the selected UI. Previously enabled UIs remain
enabled. Add `--preview` to preview provisioning without deploying.

The script reads the selected root environment's subscription, tenant, region,
Foundry project ID, model deployment, agent name and optional participant
object ID. It creates a companion `<environment>-ui` environment and copies
only those values, never `LLM_*` credentials. Contracts UI hosting also creates
its own extraction resources and grants its managed identity access.
The printed `*_UI_URL` is the hosted UI; local UIs remain the default.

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

**Existing-project alternative:** delete only the workshop agent you created,
including its versions:

```powershell
azd ai agent delete research-agent
```

Do not run `azd down --purge` against your existing project. Keep its account,
model deployments, registry and other agents. If you updated a pre-existing
workshop agent, delete only the lab version with `--version '<version>'` instead
of deleting the whole agent. Registry images and manually granted roles remain;
ask the resource administrator before removing shared artifacts or permissions.

**Workshop-provisioned project only:**

```powershell
azd down --purge
```

**Expected:** the root pre-down hook first removes the companion UI deployment,
if created, then the agent project and optional extraction resources are
deleted and purged. Keep both projects' `.azure` directories until cleanup is
finished. To remove only optional UI hosting, run `python deploy\ui.py down`.
