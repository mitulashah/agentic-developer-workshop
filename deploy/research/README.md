# Foundry-hosted research

This is a real **Agent Framework / Foundry Responses SDK** bridge, not UI hosting
or a custom FastAPI imitation. `hosting.create_server()` wraps a fresh custom
`BaseAgent` for each request. That adapter calls the same validated
`run_research(question, state_dir)` as the local application, so evidence and
inline-citation validation cannot be bypassed by serving the raw model agent.
The adapter releases one validated response chunk, not live token streaming.

## Current supported SDK

Microsoft's [migration guide](https://learn.microsoft.com/azure/foundry/agents/how-to/migrate-hosted-agent-preview)
retires `azure-ai-agentserver-agentframework` and its protocol-v1 backend.
Its latest published `1.0.0b17` additionally requires the incompatible
`agent-framework-core<=1.0.0rc3`. The supported replacement used here is
`agent-framework-foundry-hosting==1.0.0b261112`, compatible with this repository's
`agent-framework-core==1.26.0`. It uses the real `ResponsesHostServer` and
`azure-ai-agentserver-responses` protocol library. Declare protocol **2.0.0**.

The Dockerfile pins the tested bridge and protocol SDK versions. The SDK owns
Responses routing, trace-context propagation, cancellation, and lifecycle;
this application owns research validation. This does **not** change the
inference adapter: it still uses the pinned v1 Chat Completions path.

## Local SDK protocol smoke

Run from the repository root:

```powershell
python -m pip install -e ".[research,telemetry]" "agent-framework-foundry-hosting==1.0.0b261112"
$env:RESEARCH_STATE_DIR = "artifacts\research"
python -m workshop_lab.research.hosting
```

The SDK defaults to port `8088`; this module defaults to loopback binding.
In a second terminal:

```powershell
Invoke-RestMethod http://127.0.0.1:8088/readiness
$body = @{input="Compare synthetic Gulf gas supply and demand"; stream=$false; store=$true} | ConvertTo-Json
Invoke-RestMethod -Uri http://127.0.0.1:8088/responses -Method Post -ContentType application/json -Body $body
```

The POST requires real server-side `LLM_ENDPOINT`, `LLM_MODEL`, and `LLM_API_KEY`.
Missing configuration or inference failure is an error, never fake success.
Credential-free tests exercise the **actual SDK HTTP/Responses protocol** with
an explicitly labelled research-function double. They do not verify cloud
deployment or live model quality.

## Container and deployment

Build with the repository root as context, **not** `deploy/research`:

```powershell
docker build --platform linux/amd64 -f deploy/research/Dockerfile -t research-agent:local .
docker run --rm -p 127.0.0.1:8088:8088 --env-file .env research-agent:local
```

The above `-f deploy/research/Dockerfile` command automatically selects
`Dockerfile.dockerignore`. Its context allowlist excludes `.env`,
secrets, virtual environments, artifacts, Git metadata, and instructor material
before they are sent to the builder, including sensitive files below source
or fixture directories.

Never copy `.env` or credentials into the image. The Dockerfile copies only
source, public synthetic research fixtures, and packaging files. Configure
secrets at runtime using your approved deployment secret mechanism.

Use the current [official Foundry Agent Framework deployment guide](https://learn.microsoft.com/azure/foundry/how-to/develop/framework-hosted-agents?pivots=programming-language-python)
and its generated `azure.yaml`, rather than deprecated `agent.manifest.yaml`:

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

In the generated `azure.yaml`, use the `azure.ai.agent` service with `kind:
hosted`, Responses protocol version `2.0.0`, and this repository's Dockerfile /
root build context. The exact project, region, image registry, identity and
resource settings are operator-specific; this repository does not invent them
or provision Azure automatically. Inject the three `LLM_*` settings server-side;
set `RESEARCH_HOST=0.0.0.0`, `PORT=8088`, and `RESEARCH_STATE_DIR=/files/research`
for the platform's persistent session filesystem. Grant downstream permissions
to the agent's dedicated identity as required by the official runtime contract.
Verify the created version becomes active before invoking it.

The workshop's local-source providers use synthetic data and shared local
document indexes. This sample is not an enterprise multiuser authorization
design. Do not upload private/customer documents or grant broad enterprise
connector credentials. No resilient background recovery, Foundry IQ, or cloud
evaluation service is implemented.

## Deployed client

`hosted_client.ask_hosted(question)` uses `AIProjectClient` with
`DefaultAzureCredential`, `project.get_openai_client(agent_name=...)`, and the
current Responses endpoint. Configure `FOUNDRY_PROJECT_ENDPOINT` and
`FOUNDRY_AGENT_NAME`; install `azure-ai-projects==2.11.0` and `azure-identity`.
The returned SDK text must parse as a `ResearchResult`; no generic HTTP endpoint
or local inference fallback is substituted. The SDK requires `store=true` for
custom Agent Framework adapters: it cannot prove their internal storage policy.
Responses therefore persist through the SDK's local state root
(`RESEARCH_STATE_DIR/host-sdk`, or explicit `AGENTSERVER_STATE_ROOT`) or Foundry's
authorized storage in a deployed runtime. This is response persistence, not
telemetry export; use only public synthetic content. The research callback is
stateless across turns and treats the latest user message as a standalone question.

Research telemetry remains separately private by default: only allowlisted
operation names, IDs, durations, status and safe source/mode/count attributes
are exported to `research-traces.jsonl` or optional cloud exporters. SDK
automatic observability is disabled; message capture defaults to false.
Optional exporters require their documented dependencies and fail explicitly
when missing. Do not confuse a control evaluation or local protocol smoke with
genuine configured model inference, Azure deployment, or cloud evaluation.
