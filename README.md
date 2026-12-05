# Agentic developer workshop

Start here if you don't already have an agent application to work on.

We'll use a small service-desk scenario: find an available policy, answer a question, and draft a support request. A different person reviews the exact draft before the application creates a **simulated local ticket**. There are no customer records, real permission changes or production integrations.

The same application carries us through Days 1-3. Day 2 includes **270 minutes of GitHub Copilot development practice**, followed by 90 minutes on the use case. Day 4 is entirely optional.

## What you can run

| Path | What happens | What you need |
|---|---|---|
| Offline, the default | A real Microsoft Agent Framework workflow runs deterministic Python executors. No LLM or network calls. | Python and the installed dependencies |
| Live, opt-in | A Microsoft Agent Framework Agent uses Foundry model inference, a native read-only function tool and structured output. The application still validates sources and owns approvals. | The live extra, an approved Foundry project/model deployment and Azure CLI access |

Offline results test application controls, **not model quality**. Live errors do not fall back to offline success. The live path does not provision a model, create a hosted agent or deploy anything.

The application uses Microsoft Agent Framework, Azure Identity, Pydantic, SQLite and OpenTelemetry. See the [architecture and boundaries](docs/architecture.md).

## Get started

The commands below use PowerShell. Python 3.12 is recommended; the supported range is 3.11-3.14.

```powershell
git clone https://github.com/mitulashah/agentic-developer-workshop.git
Set-Location agentic-developer-workshop
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -c requirements.lock -e ".[dev]"
.\.venv\Scripts\Activate.ps1
python -m workshop_lab preflight
python -m workshop_lab run "How do I get help with a VPN connection?"
python -m workshop_lab evaluate
python -m pytest
```

If activation is blocked, use `.\.venv\Scripts\python.exe` instead of `python`; you don't need to change your global execution policy. For other platforms and the complete approval walkthrough, use the [setup guide](docs/setup.md).

## Follow the workshop

| Day | Work | Guide |
|---|---|---|
| 1 | Understand the use case, inspect the current build, exercise tools and boundaries, agree the build and evaluation plan. | [Day 1](docs/day-1.md) |
| 2 | Use Copilot to plan, implement, test and review a comparison feature and quality gate. Then start one use-case change. | [Day 2](docs/day-2.md) |
| 3 | Complete one end-to-end path, verify controls, evaluate, fix priority failures and hand it over. | [Day 3](docs/day-3.md) |
| 4, optional | Extend evaluation, tracing, automation or orchestration after the required build is complete. | [Day 4](docs/day-4-optional.md) |

There are two deliberately different starting points. **The service-request application is runnable.** The Day 2 `report.py` comparison and gate features are exercises for participants to add. Their `acceptance.py` checks start red; the application tests and existing reporting tests should pass.

Keep instructor answers outside the participant checkout and Copilot context. The existing workshop instructor kit can be used separately; this repository does not include the completed reporting solution.

## Before you adapt it

`--user alice`, `bob`, `payroll` and `guest` select **fictional identities**. Anyone running the CLI can select them. This is not Entra sign-in, delegated authorization or production security. The SQLite file is also trusted local state, not a hardened system of record.

Use synthetic or explicitly approved non-production data. Don't put credentials, customer documents or internal decks in the repo. Before using a real channel, identity provider, data source or ticketing API, agree its authorization and approval requirements and test them in the approved environment.

Workshop completion is a working, evaluated learning slice. It is not production approval.

## Sources and license

The code and workshop exercises are original lab material, released under the [MIT license](LICENSE). Dependencies retain their own licenses; this repo does not redistribute Ignite slides or other presentation assets.

- [Microsoft Agent Framework](https://github.com/microsoft/agent-framework)
- [Python workflow executors](https://learn.microsoft.com/agent-framework/workflows/executors?pivots=programming-language-python)
- [Microsoft Foundry provider](https://learn.microsoft.com/agent-framework/agents/providers/microsoft-foundry?pivots=programming-language-python)
- [Function tools](https://learn.microsoft.com/agent-framework/agents/tools/function-tools?pivots=programming-language-python)
- [Structured outputs](https://learn.microsoft.com/agent-framework/agents/structured-outputs?pivots=programming-language-python)
- [GitHub Copilot repository instructions](https://docs.github.com/en/copilot/customizing-copilot/adding-repository-custom-instructions-for-github-copilot)
