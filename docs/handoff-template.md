# Research lab handoff template

Use this template in your agreed handoff location; do not add instructor answers,
credentials or private evidence to the public checkout.

## 1. Verified slice

**Objective:** distinguish completed behavior from planned work.
**Prerequisites:** reviewed Day 3 diff and results.
Describe the question, sources, bounded improvement and negative case. Label each
step: simulated source, deterministic control, protocol smoke/double, genuine
model inference or Azure-deployed verification.

```powershell
git --no-pager diff --stat
python -m workshop_lab research status
```

**Expected:** scope and actual source status are reproducible.
**Troubleshooting:** mark model/deployment/source verification **not run** unless
the corresponding real call was observed.

## 2. Setup, state and evidence

Record Python/package versions, branch/commit when available, install command and
whether a refreshed dependency lock was actually verified. Name
`LLM_ENDPOINT`, `LLM_MODEL`, `LLM_API_KEY` and source variables without values or
keys. Record `artifacts\research` or chosen state directory; legacy SQLite files
were preserved, not reused.

For each evidence item record source/provider/mode, ID, units, observation/filing
period, retrieval/extraction date and citation/page. Identify stale, contradictory,
image-only or unsupported content. Do not present synthetic dated evidence as
current market data.

## 3. Reproduction commands

**Objective:** another participant can rerun the same local slice.
**Prerequisites:** public input files, named dependencies and source mode choices.
Replace paths/questions with your verified public examples:

```powershell
python -m pip install -e '.[dev,ui,research]'
python -m workshop_lab research status
python -m workshop_lab research ingest artifacts\research\public-report.pdf
python -m workshop_lab research search research "gas" --limit 3
python -m workshop_lab research preflight
python -m workshop_lab research ask "Summarize gas evidence with citations and limitations."
python -m workshop_lab research evaluate --out artifacts\research\handoff-local.json
python -m workshop_lab research ui
```

**Expected:** record actual outputs/exit outcomes, not hypothetical PASS.
**Troubleshooting:** note missing credentials, unsupported PDFs/templates and
unavailable sources explicitly. Include `--live` or hosting commands only if
attempted, with their separate outcome.

## 4. Checks and observability

Record focused tests, unittest/pytest/ruff/diff checks, local per-case evaluation
results and applicable legacy checks. Record comparison/gate stage completion
separately; starter acceptance remains red until participants implement it.
Generic fixtures are not model-quality results.

Record trace IDs, actual local artifact paths, allowlisted telemetry fields and
whether OTLP/Application Insights receipt was observed. No prompt/evidence/secret
capture. Preserve baseline/candidate distinctions; latency alone is not quality.
For continuous improvement, record persistent run/feedback/case/candidate/
comparison IDs, evaluation-versus-tuning split and frozen evidence provenance.
Record the exact approved promoted/rollback version and named actor, or mark
promotion not performed. Include the versioned improvement export; future
Foundry Optimizer is not integrated.

## 5. Limits and next work

No research trade execution, nominations, operational writes, real money movement
or universal RightAngle integration. PDF indexing is lexical and not OCR.
Read-only SQL templates do not establish production authorization. Local UI is
not authentication; hosted deployment requires identity, access, secrets,
retention, quotas, availability and analytical validation.

List unresolved source access, model grounding, date/unit comparability, SDK
compatibility and deployment gaps. Future Foundry IQ/cloud evaluation is optional,
not a prerequisite or an already implemented capability. Record owners/dates only
when agreed; keep required Days 1–3 independent of optional Day 4.
