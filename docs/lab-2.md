# Lab 2: work with your coding agent

This workshop teaches you to work well with GitHub Copilot as your coding
agent. The research agent from Lab 1 is the codebase you practice on. In this
lab you chat with the agent about the code, ask it for a plan, have it write a
failing test first, ask for the smallest change and have it run the tests to
validate the result. You push back whenever a suggestion is wrong.

At the end you have done each of these once, and you have a new test and a
first code change for the research-agent improvement you chose in
[Lab 1, step 4](lab-1.md#4-save-a-baseline-and-choose-your-improvement).

**Prerequisites:** Lab 1, and GitHub Copilot signed in with this repository
open.

The repository has project rules in `.github/copilot-instructions.md`, for
example "keep the agent read-only" and "keep every citation". GitHub Copilot
reads them automatically, so you don't need to repeat them in your prompts.

## 1. Chat with your coding agent about the codebase

**Why:** the agent's answers are only as good as its understanding of the code.
Check that understanding before you ask for changes.

Ask:

```text
How does the research agent answer a question? List the files involved and
what each one does. Don't change anything.
```

**Good output:** names real files such as `src/workshop_lab/research/agent.py`
(builds the agent and checks its answer has citations), `sources.py` (reads the
six sources) and `cli.py` (the `research` commands). Open one file it names and
check it is right.

**If the answer is vague or wrong:** tell the agent which files to read and ask
again. If it names a file that doesn't exist, say so. Never accept an answer
you haven't checked.

## 2. Ask the agent to develop a plan, and review it before any edits

**Why:** a plan is cheap to fix; a wrong 200-line edit is not.

The warm-up task is a small, separate script. `report.py` summarizes an
evaluation run (a JSON list of test cases, each passed or failed). You will add
a `--compare` option that shows which cases got better or worse between two
runs. The tests in `acceptance.py` already describe exactly what it must do.

See the tests fail first:

```powershell
python acceptance.py --stage compare
```

**Expected:** `FAILED (failures=2)`.

Ask:

```text
python acceptance.py --stage compare fails. Read the ComparisonChecks tests in
acceptance.py and plan the smallest change to report.py and test_report.py that
makes them pass. Show me the plan; don't edit any files yet.
```

**Good output:** a short plan that changes only `report.py` and
`test_report.py`, and keeps `python report.py <file>` working.

**Reject the plan** if it edits `acceptance.py`, `policy.json` or anything in
`fixtures\`. Those files are the exercise; changing them to get a pass is
cheating. Tell the agent why and ask for a new plan.

## 3. Ask the agent to implement the plan and validate it

**Why:** the agent can run the tests and fix its own failures, but you stay the
reviewer.

Ask:

```text
Implement the plan. Add tests to test_report.py, then run
python -m unittest -v and python acceptance.py --stage compare and fix
failures until both pass. Don't edit acceptance.py, policy.json or fixtures.
```

Read each command before you let the agent run it, and read the diff when it
finishes. Reject any change you don't understand. Then check it yourself:

```powershell
python report.py --compare fixtures\baseline.json fixtures\candidate.json
python acceptance.py --stage compare
```

**Expected:** the first command prints the following and exits with code 1,
because the `lookup` case passed before and fails now:

```text
{"regressed": ["lookup"], "fixed": ["missing_source"], "unchanged": ["denied_write", "timeout_recovery"], "missing": [], "added": []}
```

The acceptance check prints `OK`.

**Optional extra practice:** repeat steps 2 and 3 for
`python acceptance.py --stage gate`, which adds a pass/fail decision based on
`policy.json`.

## 4. Ask the agent to write a failing test first

**Why:** a failing test describes the answer behavior you want to add and
gives the agent a concrete target.

Now work on the research agent. Start a fresh conversation so the warm-up
doesn't distract the agent, and ask, filling in the improvement you chose in
Lab 1:

```text
I want to <your improvement from Lab 1, step 4> to raise <target metric>
for <evaluation question>. The desired answer behavior is <what should
change>. Find the code in src/workshop_lab/research and the tests in tests/
that cover this. Write one test for the new behavior, including the evidence
case I chose. Run python -m pytest and show why the test fails before the
change. Don't implement the change yet.
```

**Expected:** your new test fails because the desired behavior is not yet
implemented, and every other test passes. The test checks the behavior your
change controls; Lab 3 measures its effect on live answer quality.

**If the test passes straight away:** ask whether the behavior already exists
or the test misses what you intended. Refine the test or choose a different
improvement from your baseline scores.

## 5. Ask for the smallest change, then push back

**Why:** the agent often does more than you asked; keep it focused.

Ask:

```text
Make the new test pass with the smallest change. Run python -m pytest and
validate that everything passes. Don't change or delete existing assertions.
```

Review the diff and push back when the agent:

- changes or removes existing tests to make them pass;
- drops a source, ID, date, unit or citation from the evidence;
- makes up an answer when a search finds nothing, or returns sample data when
  a live source is unavailable;
- adds together quantities in different units (for example MMBtu and MW).

Say what is wrong and what you expect instead, for example: "Don't remove that
assertion; the citation must stay. Find another way."

**Expected:** `python -m pytest` passes. In [Lab 3](lab-3.md) you compare live
answer scores against your Lab 1 baseline to see whether the targeted metric
rose without lowering any other metric.

## Check your work

Ask the agent to run these and report the results, then confirm them yourself:

```powershell
python -m unittest -v
python acceptance.py --stage compare
python -m pytest
git --no-pager diff --stat
```

- All three test commands pass.
- The diff shows `report.py`, `test_report.py` and your research change, and
  nothing in `acceptance.py`, `policy.json` or `fixtures\`.
- You can explain every line the agent changed.

## Troubleshooting

- **The agent edits files when you asked only for a plan:** reject the edits
  and repeat "show me the plan; don't edit any files yet".
- **It ignores the project rules:** confirm `.github/copilot-instructions.md`
  exists and ask the agent to read it before continuing.
- **It keeps changing `acceptance.py` or the fixtures:** reject the change and
  say "Don't edit acceptance.py or fixtures" in your prompt.
- **It loops on the same failure:** stop it, share the failing test output and
  ask what the test expects before it tries another fix.
- **The research change keeps growing:** pick a smaller case from the Lab 1
  list.
