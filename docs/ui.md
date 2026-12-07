# Local cargo-review UI

The Streamlit UI runs on your machine and uses the same SQLite store and controls as the CLI. The LLM endpoint is still real; local UI does not mean a fake or offline agent.

The cargo desk shows a side-by-side term comparison with discrepancies highlighted, an agent action panel, and a separate human-review panel. Check labels come from Python reconciliation, not an LLM answer. "Within checked terms" is limited to the baseline check scope; terminal comparison remains the Day 3 exercise. The header counts only drafts and cases visible to your selected persona. Connection and storage details are tucked into the sidebar.

## Start it

From the repository root:

```powershell
python -m pip install -c requirements.lock -e ".[dev,ui]"
python -m workshop_lab ui
```

Open **http://127.0.0.1:8501**. Configure `LLM_ENDPOINT`, `LLM_MODEL` and `LLM_API_KEY` in `.env` before asking the agent. Without configuration, agent buttons are disabled; existing drafts can still be reviewed and recorded. The key is never displayed in the browser.

The server binds only to `127.0.0.1`, not your network interface. To use another port or a separate local state directory:

```powershell
python -m workshop_lab ui --port 8502 --state-dir artifacts\ui-demo
```

Stop the server with Ctrl+C in its terminal. Restart after changing `.env` or the Python check implementation.

## Complete the human review

1. Select **trader** in the sidebar. On **Cargo review**, select `CARGO-1001`, inspect the nomination/contract comparison and click **Review cargo** or **Draft exception**. A draft is not a recorded case.
2. Select **reviewer**. Open **Review & record**, select the draft, inspect the expected/observed findings and expand the exact payload and fingerprint.
3. Check **I reviewed these findings and the exact case payload**, then click **Approve reviewed draft**. The requester cannot approve their own draft.
4. Switch back to **trader** and click **Record approved case**. The backend rechecks approval, ownership, expiry, current policy and source/check freshness.
5. Open **Cases** to see the durable record. **Recover recorded case** returns the same case ID. Refreshing or reopening the UI does not lose SQLite state or create a duplicate.

Drafts expire after 15 minutes. Changed sources or checks require a fresh draft and review. Already recorded cases remain recoverable by the same draft ID. Errors are shown explicitly rather than reported as successful actions.

The reviewer can see crude-desk drafts; requesters see their own drafts/cases. Products-desk data and conversation results remain separate. The persona selector is a teaching aid, not real authentication: anyone at the local UI can select a persona.

## What is stored

`artifacts\supply-trading.sqlite` contains full assessed drafts, approval state, exception cases and scoped conversation turns. `artifacts\traces.jsonl` contains limited application traces, not API keys or prompt/source bodies. The CLI uses these same paths by default. Old `lab.sqlite` state is left untouched.

This is a synthetic exception-register transaction. Approving and recording it does not execute a trade, amend a nomination, waive contract terms or release a vessel. Don't expose this demo server or use production transactions as workshop data.
