# Lab 4, optional: host and deploy the research agent

In this optional lab you serve the research agent through the Microsoft Foundry
hosting SDK, build its container and deploy it as a Foundry hosted agent.

**Prerequisites:** Labs 1 to 3 complete and model settings in `.env`. Step 4
needs an Azure subscription.

## 1. Serve the agent locally

**Objective:** run the research agent behind the Foundry hosting SDK server.

```powershell
python -m pip install -e '.[hosted]'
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

**Expected:** a report of the live cases, including any failures.

## 4. Deploy to Azure

**Objective:** run the research agent as a Foundry hosted agent and the
research UI as a Container App.
**Prerequisites:** the [Azure deployment preparation](setup.md#optional-azure-deployment)
with the Lab 4 switches. The hosted agent and the research UI use Entra ID for
the model unless `LLM_API_KEY` is set.

```powershell
azd deploy research-agent
azd deploy research-ui
azd ai agent show research-agent
azd ai agent invoke research-agent "How exposed is the Gulf gas book if Houston weather stays mild?"
azd env get-value RESEARCH_UI_URL
```

**Expected:** `show` reports the agent version as active, and `invoke` returns a
research answer with citations. The research UI at `RESEARCH_UI_URL` shows the
sources and answers questions. Telemetry goes to Application Insights in
`rg-lab-foundry` (agent) and `rg-lab-apps` (UI).

To call the hosted agent from Python:

```powershell
python -m pip install 'azure-ai-projects==2.11.0' azure-identity
$env:FOUNDRY_PROJECT_ENDPOINT = (azd env get-value FOUNDRY_PROJECT_ENDPOINT)
$env:FOUNDRY_AGENT_NAME = 'agent-name-from-azd-ai-agent-show'
python -c "import json; from workshop_lab.research.hosted_client import ask_hosted; print(json.dumps(ask_hosted('How exposed is the Gulf gas book if Houston weather stays mild?'), indent=2))"
```

**Expected:** a validated research result. Each call is a standalone question.

**Exercise:** send the step 3 questions to the deployed agent with `ask_hosted`
and compare citations, source coverage, freshness, units, failure handling and
latency.

**Troubleshooting:**

- `azd ai agent monitor research-agent` shows the hosted agent's logs.
- An "Entra ID sign-in" error or a 401/403 from the model means the agent or
  app identity lacks a model-user role on the Foundry account. Grant the
  **Azure AI User** role, or set `LLM_API_KEY` with `azd env set` and deploy again.
- A UI that shows a placeholder page hasn't been deployed yet; run
  `azd deploy research-ui`.
- The first UI request after a period of inactivity is slow because the app
  scales to zero. Research state in the UI container resets when it restarts.

When you're done with every deployed lab, run `azd down --purge`.
