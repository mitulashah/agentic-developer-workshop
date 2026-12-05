# Day 1: understand the build before changing it

Use the starter if you don't have your own application. Configure the LLM endpoint before the session: the demonstration uses real inference, read-only cargo tools and a reviewed local case-recording step.

## Work through the agenda

| Time | Activity | What to do in this repo |
|---|---|---|
| 9:00-9:15 | Opening and outcomes | Run preflight. Agree what a successful request looks like and what this lab cannot do. |
| 9:15-10:00 | Use-case walkthrough | Describe the requester, reviewer, current workflow and desired outcome. Use the scenario below. |
| 10:00-10:45 | Current-build demonstration | Run an answer, draft, refusal and approved execution. Separate implemented behavior from proposed extensions. |
| 11:00-12:00 | Priority technical topics | Inspect the framework graph, source filter, tool contract and approval store. Pick the questions that matter for your build. |
| 1:00-1:45 | Concepts and architecture | Identify deterministic steps and model decisions. Explain why another agent isn't needed yet. |
| 1:45-2:30 | Tools, grounding, context and memory | Try source access and history isolation. Identify the evidence used for an answer. |
| 2:45-3:30 | Engineering walkthrough | Follow approval, a lost response, retry recovery and traces. |
| 3:30-4:15 | Build and evaluation plan | Choose one change, define representative cases and save a baseline. |
| 4:15-4:30 | Readiness checkpoint | Save the scope, commands, evidence and unresolved dependencies for Day 2. |

Breaks are 10:45-11:00 and 2:30-2:45; lunch is 12:00-1:00.

## Describe the Supply & Trading scenario

The [local UI](ui.md) is available for the demonstration: run `python -m workshop_lab ui`. Use Cargo review for the agent and comparison, Review & record for human approval, and Cases for the persisted result. The CLI examples below exercise the same backend.

A trader or scheduler needs to review a crude-cargo nomination against its contract. They need the linked deal, grade, quantity, units and loading window—not a generic answer about trading.

For `CARGO-1001`, the nomination is 103,000 barrels on January 18, 2027. The invented contract permits 100,000 barrels plus or minus 2%, loading January 14-16. We want the agent to explain those discrepancies and prepare an exception case without removing independent review. Success is a grounded explanation and, when requested, one reviewed local case—not an amended nomination or approved commercial deviation.

Work through these questions:

1. Who asks, who reviews and who owns the resulting request?
2. Which facts are needed to draft something useful? Which facts are missing?
3. What can be automated, and what still needs a person?
4. What happens if the source is unavailable, the user is not allowed to read it, or a tool times out?
5. Which result would you refuse to call a success?

Write the answers in your own working notes. Keep the public repository synthetic.

## Demonstrate what exists

Start with the [setup walkthrough](setup.md). Then:

```powershell
python -m workshop_lab run "Review CARGO-1001" --session day1
python -m workshop_lab run "Draft an exception for CARGO-1001" --session day1
python -m workshop_lab run "Review CARGO-1002" --session day1
python -m workshop_lab run "Review CARGO-1004" --session day1
python -m workshop_lab run "Draft an exception for CARGO-1001" --fault search_timeout --session day1
```

For each result, identify the nomination, contract, findings, model decision and application control. Show that a draft records no case. Record it only after the separate approval walkthrough.

The build has synthetic contracts/nominations, exact Python checks, a real LLM-backed framework agent, three read-only functions, reviewed local state and tests. It has no production end-user authentication, ETRM/scheduling integration or model-quality certification. A clean cargo is within the declared checks, not automatically cleared to load.

## Inspect the code

Read `src\workshop_lab\engine.py` and find the four executors and their message types. Follow one request through `domain.py`, `knowledge.py`, `live.py` and `store.py`.

Find the explicit LLM endpoint and the `get_nomination`, `get_contract` and `reconcile_cargo` functions. The model cannot choose an identity, supply replacement quantities, record a case or approve itself. Selectable CLI identities are still a teaching shortcut, not real authentication.

Open `artifacts\traces.jsonl` after a run. Match the root trace to its retrieval, planning and validation spans. The exporter deliberately omits request and policy bodies.

## Exercise grounding and memory

```powershell
python -m workshop_lab search "products" --user trader
python -m workshop_lab search "products" --user products
python -m workshop_lab run "Review CARGO-2001" --user trader
python -m workshop_lab history --user trader --session day1
python -m workshop_lab history --user reviewer --session day1
python -m workshop_lab history --user trader --session another-session
```

Explain why source filtering happens before the model sees content. Confirm that a shared session name does not share history across identities.

Stored history is bounded. The LLM sees it as untrusted context. Evaluate follow-up behavior rather than assuming that having history makes it correct. This learning slice still requires one explicit cargo ID per request.

## Select the next slice

If you don't have another use case, add **loading-terminal comparison**. `CARGO-1005` has matching grade, units, quantity and loading date, but its nominated terminal differs from the contract. That comparison is deliberately not implemented yet.

Keep the scope narrow: one deterministic discrepancy rule, agent explanation, reviewed case and checks. Don't add market forecasting, price optimization, real trades, vessel instructions or another agent.

Use [the build brief](task-briefs.md#use-case-change). Define matching/mismatched terminals, case drafting, desk denial, changed-source rejection and retry recovery. Decide what needs SME review as well as automated checks.

Save the current control baseline:

```powershell
python -m workshop_lab evaluate --state-dir artifacts\day1 --out artifacts\day1\baseline.json
python -m pytest
```

## Finish the day with evidence

You should be able to run the LLM-backed starter, explain the real and simulated components, follow one reviewed case, and show a failed path that does not become success.

Save a bounded task brief, baseline results, relevant traces and a list of access or integration gaps. Day 2 starts with Copilot practice, not an unbounded rewrite of this application.
