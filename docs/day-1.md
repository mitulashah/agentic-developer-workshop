# Day 1: understand the build before changing it

Use the starter as the current build if you don't have your own application. Don't pretend the offline path is a live agent demo. It gives us a repeatable way to examine the workflow and its controls.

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

## Describe the service-desk scenario

Alice needs help with a demo VPN connection. Today she finds the support policy, writes down the issue and sends a request for someone to review. Bob reviews the request before the service desk acts.

We want the application to return an available policy-backed answer and prepare the request without removing that review. Success is a useful answer or a reviewed simulated ticket. It is not automatic access provisioning.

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
python -m workshop_lab run "How do I get help with a VPN connection?" --session day1
python -m workshop_lab run "Draft a VPN support request" --session day1
python -m workshop_lab run "Help with an unknown widget" --session day1
python -m workshop_lab run "Draft a VPN ticket" --fault search_timeout --session day1
```

For each result, identify the source, decision and application control. Show that a draft creates no ticket. Execute only after the separate approval walkthrough.

The current build has a CLI, three fictional policies, a typed framework workflow, two planner modes, local state, approval and checks. It does not have real end-user authentication, a production channel, a remote ticketing API or a measured live-model quality baseline.

## Inspect the code

Read `src/workshop_lab/engine.py` and find the three executors and their message types. Follow one request into `knowledge.py`, then into `store.py`.

Look at `live.py` without running it. The native function tool reads policies under the application principal. The model cannot choose a user, call execute or approve its own proposal. Compare that to the selectable demo identities: those are a teaching shortcut, not real authentication.

Open `artifacts\traces.jsonl` after a run. Match the root trace to its retrieval, planning and validation spans. The exporter deliberately omits request and policy bodies.

## Exercise grounding and memory

```powershell
python -m workshop_lab search "payroll" --user alice
python -m workshop_lab search "payroll" --user payroll
python -m workshop_lab history --user alice --session day1
python -m workshop_lab history --user bob --session day1
python -m workshop_lab history --user alice --session another-session
```

Explain why source filtering happens before the model sees content. Confirm that a shared session name does not share history across identities.

The stored history is bounded. Offline mode doesn't interpret a follow-up such as "do that again." If you choose a live model later, evaluate follow-up behavior rather than assuming the presence of history makes it correct.

## Select the next slice

If you don't have another use case, add **laptop support**: one synthetic policy, a source-backed answer and a support draft that uses the existing review and simulated execution path.

Keep the scope narrow. Don't add inventory access, remote ticketing, real credentials or another agent.

Use [the build brief](task-briefs.md#use-case-change) and define a normal answer, a ticket request, a guest denial and a missing/ambiguous-source case. Decide what needs SME review as well as automated checks.

Save the current control baseline:

```powershell
python -m workshop_lab evaluate --state-dir artifacts\day1 --out artifacts\day1\baseline.json
python -m pytest
```

## Finish the day with evidence

You should be able to run the starter, explain the real and simulated components, follow one approved request, and show a failed path that does not become success.

Save a bounded task brief, baseline results, relevant traces and a list of access or integration gaps. Day 2 starts with Copilot practice, not an unbounded rewrite of this application.
