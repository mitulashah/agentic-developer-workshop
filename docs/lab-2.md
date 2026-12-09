# Lab 2: practice with Copilot, then start your improvement

Every time you change the research agent, you rerun its evaluation and need to
know whether the change made things better or worse. In this lab you use
Copilot to build that check into a small tool, `report.py`, then use the same
test-first approach to start the research-agent improvement you chose in
[Lab 1, step 4](lab-1.md#4-save-a-baseline-and-choose-your-improvement).

At the end you have a tool that compares two evaluation runs and gives a
pass/fail decision, and a test for your research improvement.

**Prerequisites:** Lab 1 and access to GitHub Copilot in your editor.

**Terms used in this lab:**

- **Evaluation run:** a JSON file listing test cases. Each case has an `id`, a
  `passed` result (`true` or `false`) and a `latency_ms` (how long it took).
- **Baseline** and **candidate:** the run before your change and the run after it.
- **Regression:** a case that passed in the baseline and fails in the candidate.
- **Acceptance check:** `acceptance.py`, a script that tests your finished
  feature. It fails until you have built the feature.

## 1. See the problem

**Why:** two runs with the same score can still hide a broken case.

```powershell
python report.py fixtures\baseline.json
python report.py fixtures\candidate.json
```

**Expected:**

```text
{"failed": ["missing_source"], "passed": 3, "total": 4}
{"failed": ["lookup"], "passed": 3, "total": 4}
```

Both runs pass 3 of 4 cases, but a different case fails in each: the candidate
fixed `missing_source` and broke `lookup`. Today `report.py` only summarizes
one run, so it cannot show this.

## 2. Plan the change with Copilot

**Why:** Copilot works best with context and tests, and you should review its
plan before it edits anything.

Open Copilot Chat in agent mode and ask:

```text
Read .github/copilot-instructions.md, report.py, test_report.py and the
ComparisonChecks tests in acceptance.py. List the changes you would make to
report.py and test_report.py to add the --compare option described in
docs/lab-2.md step 3, and the tests you would add. Don't edit anything yet.
```

**Expected:** a plan that changes only `report.py` and `test_report.py`.
Reject any plan that edits `acceptance.py`, `policy.json` or the files in
`fixtures\`; those define the exercise.

## 3. Build the comparison

**What to build:** `python report.py --compare BASELINE CANDIDATE` prints one
JSON object listing case IDs in five groups. Each list is sorted
alphabetically.

| Group | Case IDs that... |
|---|---|
| `regressed` | passed in the baseline and fail in the candidate |
| `fixed` | failed in the baseline and pass in the candidate |
| `unchanged` | have the same result in both runs |
| `missing` | are in the baseline but not in the candidate |
| `added` | are in the candidate but not in the baseline |

Exit codes: `1` if anything regressed or is missing, otherwise `0`. Exit `2`
for a bad file or arguments, with the error on stderr and nothing on stdout.
Running `report.py` with one file must still print the summary from step 1.

First confirm the acceptance check fails:

```powershell
python acceptance.py --stage compare
```

**Expected:** `FAILED (failures=2)`.

Let Copilot implement the plan, review the diff, then ask it for tests that
cover sorted output, duplicate IDs, `"passed": "false"` (a string, not a
Boolean) and a missing case. Run:

```powershell
python report.py --compare fixtures\baseline.json fixtures\candidate.json
python -m unittest -v
python acceptance.py --stage compare
```

**Expected:** the comparison prints the following and exits with code 1,
because `lookup` regressed:

```text
{"regressed": ["lookup"], "fixed": ["missing_source"], "unchanged": ["denied_write", "timeout_recovery"], "missing": [], "added": []}
```

The unit tests and the acceptance check pass (`OK`).

## 4. Add a pass/fail gate

**Why:** a team needs one yes/no answer to "can this change ship?". A
**policy** sets the rules, and the gate applies them.

**What to build:** add `--policy policy.json` to `--compare`. `policy.json`
contains `{"max_latency_ms": 1500}`. The output adds:

- `decision`: `PASS` or `FAIL`.
- `reasons`: every rule that failed, sorted: `LATENCY_LIMIT` (a candidate case
  took longer than `max_latency_ms`), `MISSING_CASE` and `REGRESSION`.

Exit codes: `0` for PASS, `1` for FAIL, `2` for bad input. A policy value that
isn't a whole number of 0 or more (for example `true`, `"950"` or `-1`), an
extra field, or `--policy` without `--compare` is bad input.

```powershell
python acceptance.py --stage gate
```

**Expected before you start:** the gate check fails. Ask Copilot to implement
the gate with tests for: a latency exactly at the limit (passes), one
millisecond over (fails), a Boolean policy value (rejected), and an added case
that must not hide a missing one. Then run:

```powershell
python report.py --compare fixtures\baseline.json fixtures\good.json --policy policy.json
python report.py --compare fixtures\baseline.json fixtures\slow.json --policy policy.json
python -m unittest -v
python acceptance.py --stage gate
```

**Expected:** `good.json` gives `"decision": "PASS"` with exit code 0, and
`slow.json` gives `"decision": "FAIL"` with `"reasons": ["LATENCY_LIMIT"]`.
`candidate.json` would fail with `REGRESSION` and `missing.json` with
`MISSING_CASE`. The tests and the gate check pass.

## 5. Start your research improvement

**Why:** the research agent's own tests work the same way. Write a test that
shows the problem, then change the code until it passes.

The agent answers a question by calling read-only search tools on its sources,
then returns a cited answer. The source code is in `src/workshop_lab/research/`
and its tests are in `tests/`.

Ask Copilot, naming the improvement you chose in Lab 1:

```text
I want to <your improvement from Lab 1, step 4>. Find the code and existing
tests involved. Propose one failing test for the problem, then the smallest
code change that makes it pass. Don't edit anything yet.
```

Review the plan, let Copilot add the test, and confirm it fails:

```powershell
python -m pytest
```

**Expected:** your new test fails and every other test passes. Then let Copilot
make the code change and rerun `python -m pytest` until everything passes. You
finish and evaluate this change in [Lab 3](lab-3.md).

Your change must keep the agent's rules:

- Every piece of evidence still shows its source, ID, date (with time zone),
  units and citation.
- No search results means no made-up answer.
- Sources stay read-only, and a live source that isn't available returns an
  error, not sample data.
- PDF citations keep their page numbers, and quantities in different units
  (for example MMBtu and MW) are never added together.

## Check your work

```powershell
python -m unittest -v
python acceptance.py --stage gate
python -m pytest
git --no-pager diff --stat
```

- The unit tests and the gate acceptance check pass.
- `git diff --stat` shows `report.py`, `test_report.py` and your research
  change, and nothing in `fixtures\`, `policy.json` or `acceptance.py`.
- `python -m pytest` passes, or only your new research test still fails.

## Troubleshooting

- **The acceptance check fails after your change:** read the failing test's
  name and expected output in `acceptance.py`, then fix `report.py`. Don't
  change the fixtures, the policy or the acceptance script.
- **`lookup` shows as unchanged or missing:** cases are matched by `id`, not by
  their position in the file.
- **A case that failed in both runs shows as regressed:** a regression must
  have passed in the baseline.
- **Your research change keeps growing:** pick a smaller failure case from the
  Lab 1 list.
- **The model isn't configured:** finish the local tests here and continue in
  [Lab 3](lab-3.md).