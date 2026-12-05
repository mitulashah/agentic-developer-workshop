# Agentic developer workshop

Start here if you don't already have an agent application to work on.

Build an agent for **oil-and-gas Supply & Trading**. A trader or scheduler reviews a physical cargo nomination against its contract, understands the discrepancies, and prepares an exception case for a separate reviewer.

The starting example is `CARGO-1001`: a fictional contract allows 100,000 barrels, plus or minus 2%, loading January 14-16, 2027. The nomination requests 103,000 barrels on January 18. The agent uses read-only tools to inspect the nomination and contract, explains the quantity and loading-window exceptions, and can draft a case. Only the application can record the **simulated local exception case**, after review.

**The agent uses a real LLM.** Give it an approved OpenAI-compatible endpoint, model/deployment name and API key. Local files and SQLite keep the data and downstream action simple; they do not replace model inference. No trade, nomination, contract or vessel instruction is changed.

The same application carries us through Days 1-3. Day 2 includes **270 minutes of GitHub Copilot development practice**, followed by 90 minutes on the use case. Day 4 is entirely optional.

## What you can run

| Component | What happens | What you need |
|---|---|---|
| Agent | Microsoft Agent Framework calls your LLM, uses native function tools and returns structured output. | An endpoint supporting Chat Completions, function calling and JSON-schema output |
| Cargo checks | Python checks grade, units, exact quantity tolerance and the inclusive loading window. | Bundled synthetic contracts and nominations |
| Reviewed action | SQLite records one approved exception case; retries recover that same case. | The fictional trader and reviewer identities |
| Local UI | Streamlit shows cargo comparisons, agent requests, an approval queue and recorded cases. | Install the `ui` extra; start `python -m workshop_lab ui` |
| Tests | Deterministic test doubles and an in-process HTTP endpoint exercise controls and the real SDK wiring. | Installed development dependencies; no real model credentials |

There is no offline agent fallback. Missing configuration and inference failures are explicit errors. Test results establish application behavior and SDK wiring, **not live-model quality**. The lab does not provision a deployment or require a hosted agent.

The application uses Microsoft Agent Framework's OpenAI integration, Pydantic, SQLite and OpenTelemetry. Azure OpenAI and compatible Microsoft Foundry inference endpoints are a natural starting point. See the [architecture and boundaries](docs/architecture.md).

## Get started

The commands below use PowerShell. Python 3.12 is recommended; the supported range is 3.11-3.14.

```powershell
git clone https://github.com/mitulashah/agentic-developer-workshop.git
Set-Location agentic-developer-workshop
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -c requirements.lock -e ".[dev,ui]"
.\.venv\Scripts\Activate.ps1
Copy-Item .env.example .env
```

Edit `.env` locally with your approved endpoint, model and key. Use the inference **base URL ending in `/v1/`**, not `/chat/completions` or a Foundry project URL. For example:

```dotenv
LLM_ENDPOINT=https://your-resource.openai.azure.com/openai/v1/
LLM_MODEL=your-deployment-name
LLM_API_KEY=replace-with-your-key
```

Start the local UI:

```powershell
python -m workshop_lab ui
```

Open **http://127.0.0.1:8501**. Use **trader** to draft an exception, **reviewer** to inspect and approve the exact payload, then **trader** to record it. The UI and CLI share SQLite state; refreshes and retries do not create a second case. See the [UI walkthrough](docs/ui.md).

The CLI remains available:

```powershell
python -m workshop_lab preflight
python -m workshop_lab run "Review CARGO-1001"
python -m workshop_lab run "Draft an exception for CARGO-1001"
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

There are two deliberately different starting points. **The cargo-review agent is runnable once its LLM is configured.** The Day 2 `report.py` comparison and gate features are exercises for participants to add. Their `acceptance.py` checks start red; the application tests and existing reporting tests should pass. The use-case extension adds loading-terminal comparison to the cargo checks.

Keep instructor answers outside the participant checkout and Copilot context. The existing workshop instructor kit can be used separately; this repository does not include the completed reporting solution.

## Before you adapt it

`--user trader`, `scheduler`, `reviewer`, `products` and `guest` select **fictional identities**. Anyone running the CLI can select them. Crude and products records are desk-scoped; review also requires a different person. This is not Entra sign-in, delegated authorization or production security.

All counterparties, vessels, terminals, dates and commercial terms are invented. The 2% tolerance is a fixture, not an industry standard. The baseline does not check pricing, credit, sanctions, demurrage or loading-terminal agreement. `within_checked_terms` means only the declared checks passed—not that a cargo is commercially cleared.

Use synthetic or explicitly approved non-production data. Requests and tool results are sent to the configured LLM and can incur charges. Don't put credentials, customer documents or internal decks in the repo. Before connecting an ETRM, scheduling or other operational system, agree its authorization, review and concurrency requirements.

Version 0.2 uses `artifacts\supply-trading.sqlite`. Previous `lab.sqlite` state is left alone.

Workshop completion is a working, evaluated learning slice. It is not production approval.

## Sources and license

The code and workshop exercises are original lab material, released under the [MIT license](LICENSE). Dependencies retain their own licenses; this repo does not redistribute Ignite slides or other presentation assets.

- [Microsoft Agent Framework](https://github.com/microsoft/agent-framework)
- [Python workflow executors](https://learn.microsoft.com/agent-framework/workflows/executors?pivots=programming-language-python)
- [OpenAI-compatible endpoints](https://learn.microsoft.com/agent-framework/hosting/self-hosting/openai-endpoints?pivots=programming-language-python)
- [Function tools](https://learn.microsoft.com/agent-framework/agents/tools/function-tools?pivots=programming-language-python)
- [Structured outputs](https://learn.microsoft.com/agent-framework/agents/structured-outputs?pivots=programming-language-python)
- [GitHub Copilot repository instructions](https://docs.github.com/en/copilot/customizing-copilot/adding-repository-custom-instructions-for-github-copilot)
