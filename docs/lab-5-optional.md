# Lab 5, optional: contract comparison app

Labs 5 and 6 add a second, separate application: a two-document contract
comparison app. It is independent of the research agent and needs no model or
Azure access in this lab. Lab 6 swaps in Azure extraction and a Microsoft
Foundry prompt agent through configuration.

The app reads two contracts, splits each into numbered sections, aligns sections
by term (payment, termination, governing law and so on) and labels every term:

| Status | Meaning |
|---|---|
| Equivalent | Same text, or wording differences with identical amounts, durations, dates and places. |
| Different | An amount, duration, date, quantity, jurisdiction or index differs. |
| Missing | The term appears in only one document. |
| Needs review | Wording differs in ways rules cannot settle, such as an added or removed "not", "neither" or "except". |

Every finding cites the section number and page in each document with the
quoted text. The sample contracts in `fixtures\contracts` are fictional.
Results are a review aid, not legal advice.

## 1. Install and compare the sample pair

**Objective:** run a comparison from the command line and read the cited output.
**Prerequisites:** Lab 1 setup (virtual environment and `.env`).

```powershell
python -m pip install -c requirements.lock -e '.[dev,ui,contracts]'
python -m workshop_lab contracts compare fixtures\contracts\gas-supply-seller.md fixtures\contracts\gas-supply-buyer.md --out artifacts\contracts\seller-vs-buyer.json
```

`workshop-contracts compare ...` is the same command.

**Expected:** JSON with `reviewer: "rules"`, both documents (name, sha256,
provider `local`, page count, sections) and 13 findings:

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

## 2. Use the app

**Objective:** compare documents in the browser and filter by status.
**Prerequisites:** step 1.

```powershell
python -m workshop_lab contracts ui
```

Open `http://127.0.0.1:8502`. The app binds to loopback only; pass `--port` to
change the port.

**Expected:**

1. **Compare** with the default sample pair shows counts for each status, a
   line describing each document and a list of terms. Different, missing and
   needs-review terms are shown first; select **Equivalent** to include matches.
2. Expanding a term shows the difference and the quoted text from each document
   side by side, with section and page citations.
3. **Upload** accepts your own pair. Local extraction reads PDF (text layer),
   Markdown and text files up to 20 MB each.
4. **Download JSON** saves the same report the CLI produces.

**Troubleshooting:** if the port is in use, run with `--port 8503`. Scanned or
image-only PDFs have no text layer; local extraction reports this instead of
guessing. Use Lab 6's Azure extractors for those files.

## 3. Compare PDFs

**Objective:** confirm page citations survive PDF extraction.
**Prerequisites:** the `contracts` extra (installs `pypdf`).

```powershell
python -m workshop_lab contracts sample-pdfs --out artifacts\contracts\samples
python -m workshop_lab contracts compare artifacts\contracts\samples\gas-supply-seller.pdf artifacts\contracts\samples\gas-supply-buyer.pdf
```

**Expected:** the same statuses as step 1, with citations such as
`gas-supply-buyer.pdf §6 p.2`. The generated PDFs are text PDFs written from the
Markdown samples; they are not committed.

**Troubleshooting:** `PDF extraction needs pypdf` means the `contracts` extra is
not installed.

## 4. Run local evaluations

**Objective:** measure comparison quality against expected results.
**Prerequisites:** step 1.

```powershell
python -m workshop_lab contracts evaluate
```

**Expected:** exit code 0 and a report at `artifacts\contracts\evaluation.json`
with 4 of 4 cases passing. The cases live in `fixtures\contracts-evals.json`:

| Case | Checks |
|---|---|
| `seller-vs-buyer` | Status for every term, extracted values for the different terms, citations with pages. |
| `buyer-vs-seller` | The same pair with documents swapped. |
| `seller-vs-renumbered` | Every term equivalent and no unexpected terms. |
| `seller-vs-buyer-pdf` | The pair rendered to PDF and extracted again. |

The app's **Evaluations** tab runs the same cases.

**Exercise:** write a third sample contract that changes one value the rules
already detect (for example the contract quantity), add a case for it, and run
the evaluations. Then add a change the rules cannot see, such as "shall" versus
"may", and record the result. That gap is what the Foundry agent in Lab 6
reviews.

**Troubleshooting:** a failing check lists the term, expected status and actual
status in the report. Fix the sample or the rules; do not loosen the expected
result to make a case pass.

## 5. Read the code

| File | Purpose |
|---|---|
| `src\workshop_lab\contracts\extraction.py` | Local, Document Intelligence and Content Understanding extractors behind one `extract(data, filename, side)` interface. |
| `src\workshop_lab\contracts\compare.py` | Term mapping, value extraction and status rules. |
| `src\workshop_lab\contracts\agent.py` | Foundry prompt agent creation, invocation and output validation (Lab 6). |
| `src\workshop_lab\contracts\evaluation.py` | Evaluation runner. |
| `src\workshop_lab\contracts\ui.py` | Streamlit app. |
| `tests\test_contracts.py` | Unit, CLI and UI tests. |

```powershell
python -m pytest tests\test_contracts.py
```

Continue to [Lab 6](lab-6-optional.md) to use Azure extraction and the Foundry
prompt agent.
