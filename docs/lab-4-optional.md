# Lab 4, optional: host the agent and connect a local UI

In this optional lab you serve the research agent through the Microsoft Foundry
hosting SDK and deploy it as a Foundry hosted agent. Run the Streamlit UI and
CLI on your machine, connected to that agent with your Entra sign-in. No UI
hosting is needed.

**Prerequisites:** Labs 1 to 3 complete and model settings in `.env`, with an
API key or `LLM_AUTH=entra` after `az login` (see [setup](setup.md#2-configure-the-model)).
Step 4 needs an Azure subscription and the **Foundry Project Manager** role on
the project, which lets you deploy hosted agents. Granting the agent model
access also needs role-assignment permission on the Foundry account, not just
the project. Calling the deployed agent needs **Foundry User** (formerly **Azure AI
User**) on the Foundry project.

## 1. Serve the agent locally

**Objective:** run the research agent behind the Foundry hosting SDK server.

```powershell
python -m pip install -c requirements.lock -e '.[ui,research,hosted]'
$env:RESEARCH_AGENT_MODE = 'local'
python -m workshop_lab research serve
```

**Expected:** the server listens on `127.0.0.1:8088`.

**Exercise:** in a second terminal, check readiness and send a question:

```powershell
Invoke-RestMethod http://127.0.0.1:8088/readiness
$body = @{input='How exposed is the Gulf gas book if Houston weather stays mild?'; stream=$false; store=$true} | ConvertTo-Json
Invoke-RestMethod -Uri http://127.0.0.1:8088/responses -Method Post -ContentType application/json -Body $body
```

**Expected:** readiness returns success, and the POST returns one complete,
cited research result. Requests must use `store=true`.

**Troubleshooting:** if installing `.[hosted]` tries to change the Agent
Framework version, stop and check the pinned versions rather than downgrading.

## 2. Build the container

**Objective:** package the research agent as the container Foundry hosts.
**Prerequisites:** Docker.

Build from the repository root, not `deploy\research`:

```powershell
docker build --platform linux/amd64 -f deploy\research\Dockerfile -t research-agent:local .
docker run --rm -p 127.0.0.1:8088:8088 --env-file .env research-agent:local
```

**Expected:** the container serves the same endpoints as step 1. `.env` is
passed at run time and is never copied into the image. Stop any local server on
port 8088 first.

**Troubleshooting:** if Docker isn't available, skip this step; step 4 builds
the image in Azure.

## 3. Record a live baseline

**Objective:** record live-model results to compare the deployed agent with.

```powershell
python -m workshop_lab research evaluate --live --out artifacts\research\lab4-live.json
```

**Expected:** the same score table as [Lab 3](lab-3.md), step 3: each research
question scored 1 to 5 for `groundedness`, `relevance`,
`response_completeness`, `citation_quality` and `limitation_quality`.

## 4. Deploy to Azure

**Objective:** deploy only the research agent to Foundry.
**Prerequisites:** the [Azure deployment preparation](setup.md#optional-azure-deployment).
Unless you explicitly configure key authentication, the agent uses its Foundry
agent identity for model access.

**Use an existing Foundry project:** follow the
[existing-project alternative](setup.md#use-an-existing-foundry-project) instead
of provisioning. It selects your existing project, model deployment and connected
registry through azd environment settings. Skip both `foundry` and `apps` layers;
run only the targeted deployment below. Without an existing configured registry,
this route stops rather than creating one. Confirm that `research-agent` is a
new workshop agent or one you intend to update.

```powershell
azd deploy research-agent
azd ai agent show research-agent
$agent = azd ai agent show research-agent -o json | ConvertFrom-Json
$projectId = azd env get-value AZURE_AI_PROJECT_ID
$accountId = $projectId -replace '/projects/[^/]+$', ''
az role assignment create --assignee-object-id $agent.instance_identity.principal_id --assignee-principal-type ServicePrincipal --role 53ca6127-db72-4b80-b1b0-d745d6d5456d --scope $accountId
azd ai agent invoke research-agent "How exposed is the Gulf gas book if Houston weather stays mild?"
```

**Expected:** the image is built in the selected registry, `show` reports the
agent version as active, and `invoke` returns a research answer with citations.
For a workshop-provisioned project, Application Insights is in `rg-lab-foundry`;
an existing project keeps its configured monitoring. No Container App is created.
The existing-project route creates only the image and hosted agent/version with
its identity, plus required role assignments; it creates no project, model
deployment, registry, extraction service, UI or monitoring resources.

The role command grants the agent identity **Foundry User** for model access;
run it as an account administrator with **Owner** or **Role Based Access Control
Administrator** on the Foundry account, or have that administrator run it for you.
Project-scoped **Foundry Project Manager** alone cannot grant this account-level
role. Allow the assignment to propagate before invoking. Skip that command when
using a server-side model key.

## 5. Connect your local CLI and UI

**Objective:** use the deployed agent without running a model on your machine.

Sign in as a participant with **Foundry User** on the Foundry project:

```powershell
python -m pip install -c requirements.lock -e '.[ui,research,hosted-client]'
az login
$env:RESEARCH_AGENT_MODE = 'hosted'
$env:FOUNDRY_PROJECT_ENDPOINT = (azd env get-value AGENT_RESEARCH_AGENT_PROJECT_ENDPOINT)
$env:FOUNDRY_AGENT_NAME = (azd env get-value AGENT_RESEARCH_AGENT_NAME)
python -m workshop_lab research preflight
python -m workshop_lab research ask "How exposed is the Gulf gas book if Houston weather stays mild?"
python -m workshop_lab research ui
```

**Expected:** preflight shows `agent_mode: "hosted"` and the configured target.
The CLI returns a cited result and a `response_id`. Open
`http://127.0.0.1:8501`: the caption shows **Agent: Foundry hosted**, the agent
name and project endpoint. Ask a question and a follow-up; **New conversation**
starts fresh.

To continue a CLI conversation, copy the returned response ID:

```powershell
python -m workshop_lab research ask "Which evidence is stale?" --previous-response-id '<response_id>'
```

Only the agent needs `LLM_*` settings. The local client uses
`DefaultAzureCredential` and your Entra sign-in, not the model API key.
**Sources**, PDF ingestion and workshop evaluations remain local; they do not
upload files to or evaluate the hosted agent. Hosted answers use its own source
configuration and state. Local trace-bound feedback is available in local mode
only. `--thread` and `--no-memory` also apply only to local mode.

**Exercise:** send the step 3 questions to the deployed agent and compare
citations, source coverage, freshness, units, failure handling and latency.

To return to Labs 1 to 3, stop the UI, switch mode and restart it:

```powershell
$env:RESEARCH_AGENT_MODE = 'local'
python -m workshop_lab research ui
```

**Expected:** the caption shows **Agent: local**. Local is also the default when
`RESEARCH_AGENT_MODE` is unset, even if a Foundry project endpoint is configured.

**Troubleshooting:**

- `azd ai agent monitor research-agent` shows the hosted agent's logs.
- Model errors name their type (authentication, HTTP, network or unknown), the
  endpoint host and a fix; see [model call errors](setup.md#model-call-errors).
  In `azd ai agent monitor`, a `Network error` usually means the endpoint isn't
  reachable from Azure, for example a private endpoint without network access.
- **Hosted agent access denied**: run `az login --tenant '<tenant-id>'` with the
  intended account and ask an administrator for **Foundry User** on the
  project. Allow role assignments to propagate.
- **Hosted agent not found**: check the project endpoint and agent name from
  `azd ai agent show research-agent`; confirm its version is active.
- If invocation reaches the agent but model access fails, assign its Foundry
  agent identity **Foundry User** on the Foundry account, or configure the
  server-side key as described in setup. Your participant role and the agent's
  model role are separate.
- A network error requires access to the project's endpoint from your machine
  and access to the model endpoint from Azure. There is no local fallback.
- If the UI still shows **Agent: local**, set the variables in the terminal
  that launches it, or update `.env`, then restart the UI.

## 6. Optional: host the UI in Azure

Skip this step for the normal lab. To host the UI as a Container App:

```powershell
python deploy\ui.py research
```

**Expected:** a separate `<agent-environment>-ui` azd environment and a research
UI URL. The script reads the root deployment's subscription, region, Foundry
project ID, model deployment and agent name, but never copies model keys.
The UI uses its managed identity to call the same hosted agent. Its local
source state is separate from the agent's state.

## 7. Clean up

**Existing Foundry project:** delete only the workshop agent you created:

```powershell
azd ai agent delete research-agent
```

This deletes the agent and its versions, not the existing project, model
deployments or registry. If you updated an existing workshop agent, use
`azd ai agent delete research-agent --version '<lab-version>'` instead. Do not
delete another team's agent or run `azd down` on the existing-project route.
Registry images and manually granted roles remain; coordinate their removal
with the resource administrator.

**Workshop-provisioned project only:**

```powershell
azd down --purge
```

**Expected:** the cleanup hook first removes the optional UI environment, if
created, then deletes the root agent resources. Keep the local `.azure` state
until cleanup completes.
