# Lab 2: work with GitHub Copilot

This workshop teaches you to work well with GitHub Copilot, the AI pair
programmer in your editor. The research agent from Lab 1 is the codebase you
practice on. In this lab you practice five GitHub Copilot skills: give it
context, ask for a plan before it edits, let tests tell it what to build,
review what it changes, and have it write a failing test before the fix.

At the end you have used each skill once, and you have a new test and a first
code change for the research-agent improvement you chose in
[Lab 1, step 4](lab-1.md#4-save-a-baseline-and-choose-your-improvement).

**Prerequisites:** Lab 1, and GitHub Copilot Chat signed in in VS Code with
this repository open.

**GitHub Copilot terms used in this lab:**

- **Chat view:** the GitHub Copilot panel in VS Code (`Ctrl+Alt+I`).
- **Ask mode:** GitHub Copilot answers and plans but doesn't change files.
- **Agent mode:** GitHub Copilot edits files and runs terminal commands for
  you, asking before it runs each command. Pick the mode from the dropdown under
  the chat input box.
- **Custom instructions:** `.github/copilot-instructions.md`. GitHub Copilot
  adds this file to every chat in this repository, so it already knows the
  project rules.
- **Context:** the files you attach to a prompt. Type `#` in the chat box and
  pick a file, or drag a file onto the chat.

## 1. Give GitHub Copilot context

**Skill:** answers are only as good as the context GitHub Copilot has.

Open `.github/copilot-instructions.md` and skim it. These rules are why
GitHub Copilot keeps the agent read-only and keeps citations. In the Chat view,
choose **Ask** mode, attach `#agent.py` and ask:

```text
How does the research agent answer a question? List the files involved and
what each one does.
```

**Good output:** names real files such as `agent.py` (builds the agent and
checks its answer has citations), `sources.py` (reads the six sources) and
`cli.py` (the `research` commands). Open one file it names and check it is
right.

**If the answer is vague:** attach the files it should read and ask again. If
it names a file that doesn't exist, tell it so; never accept an answer you
haven't checked.

## 2. Ask for a plan before any edits

**Skill:** a plan is cheap to fix; a wrong 200-line edit is not.

The warm-up task is a small, separate script. `report.py` summarizes an
evaluation run (a JSON list of test cases, each passed or failed). You will add
a `--compare` option that shows which cases got better or worse between two
runs. The tests in `acceptance.py` already describe exactly what it must do,
so you don't need to write a spec.

See the tests fail first:

```powershell
python acceptance.py --stage compare
```

**Expected:** `FAILED (failures=2)`.

Still in **Ask** mode, attach `#report.py`, `#test_report.py` and
`#acceptance.py`, then ask:

```text
python acceptance.py --stage compare fails. Read the ComparisonChecks tests in
acceptance.py and plan the smallest change to report.py and test_report.py that
makes them pass. Don't write code yet.
```

**Good output:** a short plan that changes only `report.py` and
`test_report.py`, and keeps `python report.py <file>` working.

**Reject the plan** if it edits `acceptance.py`, `policy.json` or anything in
`fixtures\`. Those files are the exercise; changing them to get a pass is
cheating. Say so in the chat and ask for a new plan.

## 3. Let GitHub Copilot build it, and review every change

**Skill:** agent mode runs the tests and fixes failures itself, but you stay
the reviewer.

Switch to **Agent** mode and ask:

```text
Implement the plan. Add tests to test_report.py, then run
python -m unittest -v and python acceptance.py --stage compare and fix
failures until both pass. Don't edit acceptance.py, policy.json or fixtures.
```

GitHub Copilot asks before it runs each command; read the command and allow
it. When it finishes, review each changed file in the chat and choose **Keep**
or **Undo**. Then check it yourself:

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

## 4. Have GitHub Copilot write a failing test first

**Skill:** a failing test proves the problem exists and tells GitHub Copilot
when it is done.

Now work on the research agent. Start a new chat (**+** in the Chat view) so
the warm-up doesn't confuse it. In **Ask** mode, ask, filling in the
improvement you chose in Lab 1:

```text
I want to <your improvement from Lab 1, step 4>. Find the code in
src/workshop_lab/research and the tests in tests/ that cover this. Propose one
test that fails today because of this problem. Don't write the fix yet.
```

Check the proposed test fails for the right reason, then switch to **Agent**
mode and ask it to add only the test and run `python -m pytest`.

**Expected:** your new test fails and every other test passes.

**If the test passes straight away:** it doesn't show the problem. Ask GitHub
Copilot why, and for a test that does.

## 5. Ask for the smallest fix, then push back

**Skill:** GitHub Copilot often does more than you asked; keep it focused.

In **Agent** mode, ask:

```text
Make the new test pass with the smallest change. Run python -m pytest until
everything passes. Don't change or delete existing assertions.
```

Review the diff and push back in the chat when GitHub Copilot:

- changes or removes existing tests to make them pass;
- drops a source, ID, date, unit or citation from the evidence;
- makes up an answer when a search finds nothing, or returns sample data when
  a live source is unavailable;
- adds together quantities in different units (for example MMBtu and MW).

**Expected:** `python -m pytest` passes. You evaluate and finish this change
in [Lab 3](lab-3.md).

## Check your work

```powershell
python -m unittest -v
python acceptance.py --stage compare
python -m pytest
git --no-pager diff --stat
```

- All three commands pass.
- The diff shows `report.py`, `test_report.py` and your research change, and
  nothing in `acceptance.py`, `policy.json` or `fixtures\`.
- You can explain every line GitHub Copilot changed.

## Troubleshooting

- **GitHub Copilot edits files in Ask mode, or won't edit in Agent mode:**
  check the mode dropdown under the chat input box.
- **It ignores the project rules:** confirm `.github/copilot-instructions.md`
  exists, then attach it to the prompt.
- **It keeps changing `acceptance.py` or the fixtures:** undo the change and
  say "Don't edit acceptance.py or fixtures" in your prompt.
- **It loops on the same failure:** stop it, paste the failing test output into
  a new prompt and ask what the test expects.
- **The research change keeps growing:** pick a smaller case from the Lab 1
  list.