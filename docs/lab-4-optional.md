# Lab 4, optional: hosting and deeper evaluation

In this optional lab you serve the research agent through the Microsoft Foundry
hosting SDK, deploy it as a Foundry hosted agent, call it from a client and
evaluate it against your local baseline.

**Prerequisites:** Labs 1 to 3 complete. Steps 2 and 3 need an Azure subscription.

## 1. Serve the agent locally with the hosting SDK

**Objective:** run the research agent behind the Foundry hosting SDK server on
your machine.
**Prerequisites:** model settings configured in `.env`.

```powershell
python -m pip install -e '.[hosted]'
python -m workshop_lab research preflight
python -m workshop_lab research serve --state-dir artifacts\research
```

**Expected:** `workshop_lab.research.hosting` wraps the research agent in
`agent_framework_foundry_hosting.ResponsesHostServer`. The SDK is pinned to
`agent-framework-foundry-hosting==1.0.0b261112`, which works with Agent Framework
core 1.26.0. The server listens on `127.0.0.1:8088`; set `RESEARCH_HOST` to change
the bind address. The CLI passes the state directory through `RESEARCH_STATE_DIR`.

**Exercise:** in a second PowerShell terminal, check readiness and send a
question:

```powershell
Invoke-RestMethod http://127.0.0.1:8088/readiness
$body = @{input='Compare synthetic Gulf gas supply and demand'; stream=$false; store=$true} | ConvertTo-Json
Invoke-RestMethod -Uri http://127.0.0.1:8088/responses -Method Post -ContentType application/json -Body $body
```

**Expected:** readiness returns success, and the POST returns one complete,
cited research result (no token streaming). If model settings are missing, the
POST returns an error. Requests must use `store=true`; the SDK rejects
`store=false`. The SDK stores responses under `<research-state-dir>\host-sdk`
(`AGENTSERVER_STATE_ROOT`). Use only public or synthetic questions.

You can also start the server directly. Stop the CLI server first so the port
is free:

```powershell
$env:RESEARCH_STATE_DIR = 'artifacts\research'
python -m workshop_lab.research.hosting
```

The server speaks the Responses protocol to clients; the agent still calls the
model through the Chat Completions API.
**Troubleshooting:** if installing `.[hosted]` tries to change the Agent Framework
core version, stop and check the pinned versions rather than downgrading.

## 2. Deploy as a Foundry hosted agent

**Objective:** run the same research agent as a Foundry hosted agent.
**Prerequisites:** an Azure subscription and Foundry project with hosted-agent
support, an approved region and model, permissions to create resources, container
registry access and an agreed cost and retention plan. Read the
[deployment guide](../deploy/research/README.md) and the
[Foundry hosted-agent migration guide](https://learn.microsoft.com/azure/foundry/agents/how-to/migrate-hosted-agent-preview).
Deployment uses hosted-agent protocol **2.0.0**, a dedicated agent identity and a
dedicated agent endpoint.

Build and run the container locally first, from the repository root with Docker
installed:

```powershell
docker build --platform linux/amd64 -f deploy\research\Dockerfile -t research-agent:local .
docker run --rm -p127.0.0.1:8088:8088 --env-file .env research-agent:local
```

**Expected:** the container serves the SDK server on port 8088. `.env` is passed
at run time and is not copied into the image. Stop any local server on port 8088
before starting the container.

Install Azure Developer CLI 1.27.1 or later and the Foundry agents extension:

```powershell
azd auth login
azd ext install azure.ai.agents
```

**Exercise:** read `azure.yaml` at the repository root. The `research-agent`
service is an `azure.ai.agent` using Responses protocol `2.0.0`, the
repository root as build context and `deploy/research/Dockerfile`. It reads
`LLM_ENDPOINT`, `LLM_MODEL` and `LLM_API_KEY` from the azd environment and sets
`RESEARCH_HOST=0.0.0.0`, `PORT=8088` and `RESEARCH_STATE_DIR=/files/research` for
the container. Use `0.0.0.0` only in the deployed container, never for your
local server.

Deploy only the research agent (see [Lab 9](lab-9-optional.md) for every lab):

```powershell
azd env new research
azd env set DEPLOY_CONTRACTS false
azd env set DEPLOY_FINANCE false
azd provision
azd env set LLM_API_KEY '<key>'
azd deploy research-agent
azd ai agent show research-agent
azd ai agent monitor research-agent
```
**Expected:** the hosted agent is running and answers an authenticated request.
**Exercise:** send one synthetic question and check citations, source activity,
trace IDs and missing-source handling. Note who will clean up the resources.
**Troubleshooting:** check the `azd` output and agent logs. Record any blocker in
your handoff.

### Call the hosted agent from Python

`FOUNDRY_PROJECT_ENDPOINT` and `FOUNDRY_AGENT_NAME` configure the client, not the
research model. The client calls `get_openai_client(agent_name=...)` from the
Projects SDK, which targets the agent endpoint. Replace the placeholders with
your project endpoint and agent name:

```powershell
python -m pip install 'azure-ai-projects==2.11.0' azure-identity
$env:FOUNDRY_PROJECT_ENDPOINT = 'https://your-account.services.ai.azure.com/api/projects/your-project'
$env:FOUNDRY_AGENT_NAME = 'your-deployed-research-agent'
python -c "import json; from workshop_lab.research.hosted_client import ask_hosted; print(json.dumps(ask_hosted('Compare synthetic Gulf gas supply and demand with citations and limitations.'), indent=2))"
```

**Expected:** the command prints a validated research result. A malformed
response or service error raises an error. The client sends `store=true`, so
the hosted service retains responses.
**Troubleshooting:** check the agent status, identity permissions, project
endpoint and runtime model settings one at a time.

## 3. Evaluate the deployed agent

**Objective:** compare live and deployed behavior with your local baseline.
**Prerequisites:** a configured model or a deployed agent; public inputs.

```powershell
python -m workshop_lab research evaluate --live --out artifacts\research\lab4-live.json
```

**Expected:** this command evaluates the model configured in your local
environment; it does not call the deployed agent.
**Exercise:** send the same cases to the deployed agent with `ask_hosted` and
compare citations, source coverage, freshness, units, failure handling, latency
and cost. Include negative cases.
**Troubleshooting:** keep failed cases and source-mode labels in the report. If
credentials are missing, skip this step and note it.

## 4. Plan Foundry IQ and cloud evaluation

**Objective:** plan a next experiment with Foundry IQ retrieval or cloud
evaluation.
**Prerequisites:** the required labs complete and an agreed scope.

```powershell
python -m workshop_lab research status
python -m workshop_lab research evaluate --out artifacts\research\future-baseline.json
```

**Expected:** these commands record a local baseline to compare against. The lab
does not include Foundry IQ retrieval or cloud evaluation.
**Exercise:** design a permission-aware Foundry IQ retrieval source that keeps
citations, source dates, units and clear unavailable-source errors. Separately
plan cloud evaluation datasets, evaluator versions, grounding checks, access,
retention and budget.
**Troubleshooting:** confirm service availability, SDK versions and permissions
in your subscription before committing to the plan.
