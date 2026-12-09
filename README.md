# OGE Agentic Developer Workshop

Learn to work with GitHub Copilot by building a research agent for a fictional
energy trading desk. The agent answers
questions across research PDFs, Snowflake, RightAngle, weather, company
financials and ERCOT, and cites the evidence behind every answer. Optional labs
add a contract comparison app and a finance analysis app.

The sample data is synthetic. Every source runs in simulated mode by default;
Weather, financials, Snowflake and ERCOT can be switched to a live connection
through configuration, and RightAngle through a read-only service you provide;
see [Lab 1, step 5](docs/lab-1.md#5-graduate-to-live-sources). Live ERCOT uses
the ERCOT Public API with your credentials; without them it uses a local mock
API and labels results `mock`. An optional ercot.com search adds market notices
and reports.

## Prerequisites

- Git, PowerShell and Python 3.11 to 3.14 (3.12 recommended).
- GitHub Copilot access for Labs 2 and 3.
- A model deployment that supports tool calling and structured output, for
  asking the agent questions, with an API key or Entra ID access to it.
- An Azure subscription for the optional Azure labs and deployment steps.

Start with [setup](docs/setup.md).

## Labs

The full lab runs 2.5 days. Labs 1 to 3 are the core route; take them in order.
The optional labs are independent of each other: Labs 4 then 5, Labs 6
then 7, and Labs 8 then 9.

| Lab | What you do | Guide |
|---|---|---|
| 1 | Check sources, add a research PDF, ask questions the agent answers from all its sources, save a baseline. | [Lab 1](docs/lab-1.md) |
| 2 | Practice core GitHub Copilot skills: context, planning, test-first changes and review. Start your research improvement. | [Lab 2](docs/lab-2.md) |
| 3 | Finish the improvement, score the agent's answers for content, improve the weakest answer one change at a time and inspect telemetry. | [Lab 3](docs/lab-3.md) |
| 4, optional | Deploy the research agent to Foundry and connect a locally running UI and CLI. | [Lab 4](docs/lab-4-optional.md) |
| 5, optional | Add conversation history, memory and Foundry IQ document retrieval to the research agent. | [Lab 5](docs/lab-5-optional.md) |
| 6, optional | Compare two contracts clause by clause with a Foundry prompt agent that summarizes the differences. | [Lab 6](docs/lab-6-optional.md) |
| 7, optional | Use Azure extraction and evaluate the Foundry agent from the local app. | [Lab 7](docs/lab-7-optional.md) |
| 8, optional | Analyze Excel finance workbooks with a Foundry prompt agent and trace every figure to its cells. | [Lab 8](docs/lab-8-optional.md) |
| 9, optional | Use Power BI and Foundry IQ and evaluate the Foundry agent from the local app. | [Lab 9](docs/lab-9-optional.md) |

UIs run on your machine by default and use your Entra sign-in to call Foundry
agents. Azure UI hosting is a separate [optional step](docs/setup.md#optional-azure-ui-hosting);
the root `azd up` and `azd deploy` never deploy a UI.

## References and license

Workshop material is [MIT licensed](LICENSE); dependencies and public source
documents keep their own licenses.

- [Agent architecture and diagrams](docs/architecture.md)
- [One-off Azure AI Search setup](docs/ai-search-setup.md): create the PDF search
  pipeline and Foundry IQ knowledge source without the labs
- [Microsoft Agent Framework](https://github.com/microsoft/agent-framework)
- [Foundry Agent Service](https://learn.microsoft.com/azure/ai-foundry/agents/overview)
- [OpenTelemetry Python](https://opentelemetry.io/docs/languages/python/)
