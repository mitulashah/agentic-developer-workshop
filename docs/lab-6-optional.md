# Lab 6, optional: contract comparison app and agent

Labs 6 and 7 add a second, separate application: a two-document contract
comparison app. It is independent of the research agent.

The app reads two contracts, splits each into numbered sections, aligns sections
by term (payment, termination, governing law and so on) and labels every term
**equivalent**, **different**, **missing** or **needs review**. A Microsoft
Foundry prompt agent named `contract-comparison` reviews the terms the rules
cannot settle and summarizes how the two documents differ. Every finding cites
the section number and page in each document with the quoted text. The sample
contracts in `fixtures\contracts` are fictional. Results are a review aid, not
legal advice.

Steps 1, 4 and 5 run locally without Azure. Steps 2 and 3 use the agent and
need a Microsoft Foundry project with a deployed chat model that supports
structured outputs, and `az login` with the **Azure AI User** role on the
project. Model calls may incur charges.

## 1. Install and compare the sample pair

**Objective:** run a comparison from the command line and read the cited output.
**Prerequisites:** Lab 1 setup (virtual environment and `.env`).

```powershell
python -m pip install -c requirements.lock -e '.[dev,ui,contracts]'
python -m workshop_lab contracts compare fixtures\contracts\gas-supply-seller.md fixtures\contracts\gas-supply-buyer.md --out artifacts\contracts\seller-vs-buyer.json
```

`workshop-contracts compare ...` is the same command.

**Expected:** a JSON report with 13 findings:

- Different: payment terms (20 vs 25 days), termination (30 vs 60 days) and
  governing law (Texas vs New York).
- Missing: force majeure (only in Document A) and credit support (only in
  Document B).
- Needs review: confidentiality and assignment.
- Equivalent: the remaining six terms.

Each finding has `a` and `b` citations such as `gas-supply-seller.md §6 p.2`.

**Exercise:** open both sample files and confirm each "different" value and
each citation against the source text. Then compare the seller form with
`gas-supply-seller-renumbered.md`. The sections are reordered and renumbered,
but every term should be equivalent.

**Troubleshooting:** `No numbered sections found` means the file has no
headings like `## 6. Payment Terms` or `6. Payment Terms`. `File not found`
paths are relative to the current directory.

## 2. Create the comparison agent

**Objective:** create the `contract-comparison` prompt agent in your Foundry
project and use it to review and summarize the sample pair.
**Prerequisites:** step 1 and the Foundry project described above.

Add the settings to `.env`, or set them in the current shell. Use the same
project and model deployment for either creation option:

```powershell
$env:FOUNDRY_PROJECT_ENDPOINT = 'https://your-resource.services.ai.azure.com/api/projects/your-project'
$env:CONTRACTS_AGENT_MODEL = 'your-model-deployment'
```

The default agent name is `contract-comparison`. To use another name, set
`CONTRACTS_AGENT_NAME` to that exact name in `.env` or the current shell.

### Option A: create with the CLI

```powershell
python -m workshop_lab contracts agent-create
```

**Expected:** `agent-create` prints `{"name": "contract-comparison", "version": "1"}`;
running it again creates the next version. Inspect the agent in the Foundry
portal.

### Option B: create manually in the new Foundry portal

1. Open [Microsoft Foundry](https://ai.azure.com/nextgen) with **New Foundry**
   enabled, and select the project matching `FOUNDRY_PROJECT_ENDPOINT`.
   Follow the new portal's [agent creation navigation](https://learn.microsoft.com/en-us/training/support/mcp-get-started-foundry#create-an-agent):
   **Build** > **Agents** > **Create agent**.
2. Enter `contract-comparison` as the **Agent name**, or the exact value of
   `CONTRACTS_AGENT_NAME`, and select **Create**. Use a text prompt agent,
   without extra tools or an optional harness.
3. In **Model**, select the deployed model whose deployment name equals
   `CONTRACTS_AGENT_MODEL`. It must support structured outputs. In
   **Instructions**, paste the entire contents of
   [`src\workshop_lab\prompts\contracts\instructions.md`](../src/workshop_lab/prompts/contracts/instructions.md),
   without Markdown code fences, then save the agent.
4. Configure the strict JSON response format, not just instructions asking for
   JSON. The exact definition is `text.format` in
   [`deploy\agents\contracts.json`](../deploy/agents/contracts.json).
   Print the complete object to copy:

   ```powershell
   (Get-Content -Raw deploy\agents\contracts.json | ConvertFrom-Json).text.format | ConvertTo-Json -Depth 100
   ```

   It specifies `type: "json_schema"`, name `contract_review`, `strict: true`,
   and the nested `schema`. If your portal exposes response-format settings,
   use these exact values and the complete nested schema, then save.
   The documented portal creation flow does not describe a schema editor.
   If you cannot set all these values there, finish configuration with:

   ```powershell
   python -m workshop_lab contracts agent-create
   ```

   This creates a new version under the same name with the repository's exact
   instructions, model deployment and strict schema. A portal-only agent
   without that schema can return free-form text, which fails with
   `Agent response failed validation: not JSON`.
5. Continue with the verification below. The CLI and the app in step 3 use the
   same project endpoint and agent name; no app changes or separate publishing
   step are needed.

### Verify either option

```powershell
python -m workshop_lab contracts compare fixtures\contracts\gas-supply-seller.md fixtures\contracts\gas-supply-buyer.md --reviewer foundry --out artifacts\contracts\seller-vs-buyer-agent.json
```

**Expected:** the comparison report has `reviewer: "foundry-agent"`, the agent
name and a `summary` of how Document B differs from Document A. The agent decides the
status of confidentiality and assignment, the two terms the rules could not
settle, and cites both documents for each. The other statuses match step 1.

**Troubleshooting:** `Set CONTRACTS_AGENT_MODEL` means the deployment name is
missing. A 403 means your identity lacks the project role.
`Agent call failed` can mean the agent name does not exist in the configured
project: check the project endpoint and exact name, including
`CONTRACTS_AGENT_NAME`. A deployment without structured-output support fails
at creation or first call; choose a supported deployment and create a new
version. For a manually created agent returning prose or malformed JSON,
check that the saved version includes the complete strict `contract_review`
response format, not only the instructions; use `agent-create` to restore it.
If the CLI-created version is not being used, check the agent's version or
endpoint settings: calls by name use the latest version by default, but a
pinned version stays active after `agent-create`. Switch routing back to
**Always use latest** so the new version is used; see
[agent version routing](https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/configure-agent#understand-the-agent-object-model).
`Agent response failed validation` also names content checks such as a missing
citation or a number in the summary that is not in either document; confirm
the exact instructions and schema before retrying.

## 3. Use the app

**Objective:** compare documents in the browser, with the agent reviewing and
summarizing the differences.
**Prerequisites:** step 2. Without step 2 the app compares with rules only.

```powershell
python -m workshop_lab contracts ui
```

Open `http://127.0.0.1:8502`. The app binds to loopback only; pass `--port` to
change the port.

The UI runs on your machine. Extraction and comparison stay local; your
Entra sign-in calls the Foundry agent for wording review and the summary.
To host the UI in Azure instead, first complete the
[Azure preparation](setup.md#optional-azure-deployment), publish with
`azd deploy contracts-agent`, then run `python deploy\ui.py contracts`.
The optional UI project reads the root subscription, region, Foundry project
ID and model deployment and prints its URL. `azd down --purge` removes both
deployment paths.

**Expected:**

1. **Compare** with the default sample pair calls the agent and shows its
   summary of the differences, counts for each status and a list of terms.
   The caption reads **Review: Foundry agent**. Different, missing and
   needs-review terms are shown first; select **Equivalent** to include matches.
2. Expanding a term shows the difference and the quoted text from each document
   side by side, with section and page citations. Terms the agent decided show
   **Reviewed by Foundry agent**.
3. **Processing options** > **Review: Rules** compares without the agent. It
   is the default when `FOUNDRY_PROJECT_ENDPOINT` is not set.
4. **Upload** accepts your own pair. Local extraction reads PDF (text layer),
   Markdown and text files up to 20 MB each. Changing either document clears
   the previous result.
5. **Document details** shows each file's hash and section count, and
   **Export** > **Download JSON** saves the same report the CLI produces.

**Troubleshooting:** if the port is in use, run with `--port 8503`. `Agent call
failed` means the agent doesn't exist in the project set by
`FOUNDRY_PROJECT_ENDPOINT`; run step 2, or choose **Review: Rules**. Scanned or
image-only PDFs have no text layer and local extraction reports an error. Use
Lab 7's Azure extractors for those files.

## 4. Compare PDFs

**Objective:** confirm page citations survive PDF extraction.
**Prerequisites:** the `contracts` extra (installs `pypdf`).

```powershell
python -m workshop_lab contracts sample-pdfs --out artifacts\contracts\samples
python -m workshop_lab contracts compare artifacts\contracts\samples\gas-supply-seller.pdf artifacts\contracts\samples\gas-supply-buyer.pdf
```

**Expected:** the same statuses as step 1, with citations such as
`gas-supply-buyer.pdf §6 p.2`.

**Troubleshooting:** `PDF extraction needs pypdf` means the `contracts` extra is
not installed.

## 5. Run local evaluations

**Objective:** measure comparison quality against expected results.
**Prerequisites:** step 1.

```powershell
python -m workshop_lab contracts evaluate
```

**Expected:** exit code 0 and a report at `artifacts\contracts\evaluation.json`
with 4 of 4 cases passing. The cases live in `fixtures\contracts-evals.json`.

**Exercise:** write a third sample contract that changes one value the rules
already detect (for example the contract quantity), add a case for it, and run
the evaluations. Then add a change the rules cannot see, such as "shall" versus
"may", and record the result. That gap is what the agent reviews; Lab 7
evaluates it.

**Troubleshooting:** a failing check lists the term, expected status and actual
status in the report. Fix the sample or the rules; do not loosen the expected
result to make a case pass.

## 6. Read the code

| File | Purpose |
|---|---|
| `src\workshop_lab\contracts\extraction.py` | Local, Document Intelligence and Content Understanding extractors behind one `extract(data, filename, side)` interface. |
| `src\workshop_lab\contracts\compare.py` | Term mapping, value extraction and status rules. |
| `src\workshop_lab\contracts\agent.py` | Prompt agent creation, the request sent to it, and validation of its findings and summary. |
| `src\workshop_lab\contracts\evaluation.py` | Evaluation runner. |
| `src\workshop_lab\contracts\ui.py` | Streamlit app. |
| `tests\test_contracts.py` | Unit, CLI and UI tests. |

```powershell
python -m pytest tests\test_contracts.py
```

Continue to [Lab 7](lab-7-optional.md) to use Azure extraction, evaluate the
agent from the local app. Azure UI hosting is optional.
