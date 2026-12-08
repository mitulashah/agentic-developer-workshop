# Foundry-hosted research

This folder hosts the research agent with the Agent Framework Foundry hosting
SDK. `hosting.create_server()` wraps a custom `BaseAgent` that calls the same
`run_research(question, state_dir)` used by the CLI, so hosted answers get the
same evidence and citation checks. Each request returns one complete response
chunk; tokens are not streamed.

## SDK versions

The older `azure-ai-agentserver-agentframework` package is retired (see the
[migration guide](https://learn.microsoft.com/azure/foundry/agents/how-to/migrate-hosted-agent-preview)),
and its latest `1.0.0b17` requires `agent-framework-core<=1.0.0rc3`. This
repository uses `agent-framework-foundry-hosting==1.0.0b261112`, which works
with `agent-framework-core==1.26.0`. It runs `ResponsesHostServer` from
`azure-ai-agentserver-responses`. Declare Responses protocol **2.0.0**.

The Dockerfile pins the hosting and protocol SDK versions. Model calls still use
the v1 Chat Completions endpoint from `LLM_ENDPOINT`.

## Run locally

Run from the repository root:

```powershell
python -m pip install -e ".[research,telemetry]" "agent-framework-foundry-hosting==1.0.0b261112"
$env:RESEARCH_STATE_DIR = "artifacts\research"
python -m workshop_lab.research.hosting
```

The server listens on `127.0.0.1:8088` by default. In a second terminal:

```powershell
Invoke-RestMethod http://127.0.0.1:8088/readiness
$body = @{input="Compare synthetic Gulf gas supply and demand"; stream=$false; store=$true} | ConvertTo-Json
Invoke-RestMethod -Uri http://127.0.0.1:8088/responses -Method Post -ContentType application/json -Body $body
```

**Expected:** readiness returns success, and the POST returns a research answer
with citations. The POST needs `LLM_ENDPOINT`, `LLM_MODEL` and `LLM_API_KEY` set
on the server. Missing or failed configuration returns an error.

## Build the container

Build with the repository root as context, **not** `deploy/research`:

```powershell
docker build --platform linux/amd64 -f deploy/research/Dockerfile -t research-agent:local .
docker run --rm -p 127.0.0.1:8088:8088 --env-file .env research-agent:local
```

With `-f deploy/research/Dockerfile`, Docker uses `Dockerfile.dockerignore`,
which keeps `.env`, secrets, virtual environments, artifacts and Git metadata
out of the build. The image contains only source, sample research data and
packaging files. Pass secrets at runtime; never copy `.env` into the image.

## Deploy to Foundry

Follow the [Foundry Agent Framework deployment guide](https://learn.microsoft.com/azure/foundry/how-to/develop/framework-hosted-agents?pivots=programming-language-python),
which generates `azure.yaml` (not the deprecated `agent.manifest.yaml`):

```powershell
# Azure Developer CLI >=1.23.0; existing authorized Foundry project/registry required.
azd auth login
azd ext install azure.ai.agents
azd ai agent init
# Review the generated configuration before provisioning resources.
azd up
azd ai agent show
azd ai agent monitor
```

In `azure.yaml`, configure:

- The `azure.ai.agent` service with `kind: hosted` and Responses protocol
  version `2.0.0`.
- This repository's Dockerfile with the repository root as build context.
- Server-side settings `LLM_ENDPOINT`, `LLM_MODEL` and `LLM_API_KEY`.
- `RESEARCH_HOST=0.0.0.0`, `PORT=8088` and `RESEARCH_STATE_DIR=/files/research`.

Choose your own project, region, registry and identity. Grant downstream
permissions to the agent's identity. Wait until the new agent version is active
before calling it. Use only public or synthetic documents.

## Call the deployed agent

`hosted_client.ask_hosted(question)` uses `AIProjectClient` with
`DefaultAzureCredential` and `project.get_openai_client(agent_name=...)`.

1. Install `azure-ai-projects==2.11.0` and `azure-identity`.
2. Set `FOUNDRY_PROJECT_ENDPOINT` and `FOUNDRY_AGENT_NAME`.
3. Call `ask_hosted` with a question.

**Expected:** a parsed `ResearchResult`. Each call is a standalone question;
earlier turns are not used.

## Storage and telemetry

The SDK requires `store=true`, so responses are saved under
`RESEARCH_STATE_DIR/host-sdk` locally (or `AGENTSERVER_STATE_ROOT` if set), or in
Foundry storage when deployed.

Research telemetry exports only operation names, IDs, durations, status and
source, mode and count attributes, to `research-traces.jsonl` or an optional
cloud exporter. SDK automatic observability and message capture are off. An
optional exporter with missing dependencies reports an error.
