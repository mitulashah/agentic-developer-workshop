# Trading Analytics & Research lab

Build a research agent for a fictional energy trading desk. The agent answers
questions across research PDFs, Snowflake, RightAngle, weather, company
financials and ERCOT, and cites the evidence behind every answer. Optional labs
add a contract comparison app and a finance analysis app.

The sample data is synthetic. Each source runs in simulated mode by default and
can be switched to a live connection through configuration.

## Start here

**Prerequisites:** Git, Python 3.11 to 3.14 (3.12 recommended) and PowerShell.

```powershell
git clone https://github.com/mitulashah/agentic-developer-workshop.git
Set-Location agentic-developer-workshop
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e '.[dev,ui,research]'
Copy-Item .env.example .env
python -m workshop_lab research status
python -m workshop_lab research search snowflake "gas" --limit 3
python -m workshop_lab research evaluate --out artifacts\research\baseline.json
```

**Expected:** `status` lists each source with its mode and availability,
`search` returns cited evidence, and `evaluate` writes a report. The document
library is empty until you ingest a PDF.

**Troubleshooting:** if activation is blocked, run
`.\.venv\Scripts\python.exe` in place of `python`. See [setup](docs/setup.md)
for model configuration and live sources.

To ask the agent questions, add your model endpoint to `.env`:

```dotenv
LLM_ENDPOINT=https://your-resource.openai.azure.com/openai/v1/
LLM_MODEL=your-model-or-deployment
LLM_API_KEY=replace-with-your-key
```

```powershell
python -m workshop_lab research preflight
python -m workshop_lab research ask "Compare Gulf gas position evidence with weather and ERCOT demand; cite sources and explain time and unit mismatches."
python -m workshop_lab research ui
```

**Expected:** `ask` returns an answer with citations, the tools the agent used
and any limitations. `ui` opens the research app in your browser. Model calls
may incur charges.

## Labs

The full lab runs 2.5 days. Work through the labs in order.

| Lab | What you do | Guide |
|---|---|---|
| 1 | Install, inspect sources, ingest a PDF, compare SQL/ETRM and public evidence, ask a cross-source question. | [Lab 1](docs/lab-1.md) |
| 2 | Practice Copilot-assisted changes, then start a research improvement. | [Lab 2](docs/lab-2.md) |
| 3 | Finish the improvement, evaluate it, inspect telemetry and run the feedback improvement loop. | [Lab 3](docs/lab-3.md) |
| 4, optional | Host the research agent with the Foundry hosting SDK. | [Lab 4](docs/lab-4-optional.md) |
| 5, optional | Compare two contracts clause by clause and run local evaluations. | [Lab 5](docs/lab-5-optional.md) |
| 6, optional | Use Azure Document Intelligence or Content Understanding and a Foundry prompt agent reviewer. | [Lab 6](docs/lab-6-optional.md) |
| 7, optional | Analyze Excel finance workbooks and trace every figure to its cells. | [Lab 7](docs/lab-7-optional.md) |
| 8, optional | Use a Power BI semantic model through Fabric IQ MCP, Foundry IQ context and a Foundry prompt agent. | [Lab 8](docs/lab-8-optional.md) |
| 9, optional | Deploy the agent, the prompt agents and all three apps to Azure with azd and Bicep. | [Lab 9](docs/lab-9-optional.md) |

Reference: [setup](docs/setup.md), [architecture](docs/architecture.md),
[UI](docs/ui.md), [task briefs](docs/task-briefs.md) and
[handoff template](docs/handoff-template.md).

## Commands

Research agent, `python -m workshop_lab research <command>` or
`workshop-research <command>`:

```text
status [--state-dir PATH]
search SOURCE QUERY [--state-dir PATH] [--limit N]
ingest PATH [--state-dir PATH]
ask QUESTION [--state-dir PATH]
evaluate [--state-dir PATH] [--live] [--out PATH]
ui [--state-dir PATH]
serve [--state-dir PATH]
preflight
```

The [improvement loop](docs/lab-3.md#5-close-the-continuous-improvement-loop)
adds `feedback`, `curate`, `candidate`, `compare`, `promote`, `rollback`,
`improvement-status` and `improvement-export`.

Contract comparison (Labs 5 and 6), `python -m workshop_lab contracts <command>`
or `workshop-contracts <command>`: `extract`, `compare`, `evaluate`,
`agent-create`, `sample-pdfs` and `ui`. Install with
`pip install -e ".[contracts]"`.

Finance analysis (Labs 7 and 8), `python -m workshop_lab finance <command>` or
`workshop-finance <command>`: `load`, `analyze`, `context`, `evaluate`,
`agent-create`, `sample-workbooks` and `ui`. Install with
`pip install -e ".[finance]"`.

Local state is stored under `artifacts\research`, `artifacts\contracts` and
`artifacts\finance`.

## References and license

Workshop material is [MIT licensed](LICENSE); dependencies and public source
documents keep their own licenses.

- [Microsoft Agent Framework](https://github.com/microsoft/agent-framework)
- [Agent function tools](https://learn.microsoft.com/agent-framework/agents/tools/function-tools?pivots=programming-language-python)
- [Structured output](https://learn.microsoft.com/agent-framework/agents/structured-outputs?pivots=programming-language-python)
- [Foundry Agent Service](https://learn.microsoft.com/azure/ai-foundry/agents/overview)
- [OpenTelemetry Python](https://opentelemetry.io/docs/languages/python/)
