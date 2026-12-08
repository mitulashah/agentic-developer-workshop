from __future__ import annotations

import json
import os

import streamlit as st
from dotenv import load_dotenv

from workshop_lab.finance.calc import ALL, METRICS, Calculator, resolve_cells
from workshop_lab.finance.evaluation import run_analysis
from workshop_lab.finance.models import Analysis, Dataset, FinanceError
from workshop_lab.finance.sources import ExcelSource, FoundryIQContext, PowerBISource, samples_dir

SAMPLES = {
    "Sample ledger": "northwind-fy2026.xlsx",
    "Sample with data issues": "northwind-data-issues.xlsx",
}
ANALYSES = {"summary": "Summary", "variance": "Actual vs budget", "trend": "Trend"}
REVIEW_LABELS = {"rules": "Rules", "foundry": "Foundry agent"}
ISSUE_LABELS = {
    "missing_value": "Missing value",
    "invalid_value": "Not a number",
    "uncached_formula": "Formula without value",
    "mixed_currency": "Mixed currency",
    "not_calculated": "Not calculated",
}
TREND_METRICS = [m for m in METRICS if m != "gross_margin_pct"]


def error_message(error: Exception) -> str:
    if isinstance(error, FinanceError):
        return str(error)
    return f"Unexpected error: {type(error).__name__}."


def _dataset() -> Dataset | None:
    source = st.segmented_control(
        "Source", ["Excel", "Power BI"], default="Excel", key="finance_source"
    )
    if source == "Power BI":
        configured = bool(os.getenv("POWERBI_SEMANTIC_MODEL_ID", "").strip())
        st.caption("Power BI · configured" if configured else "Power BI · not configured")
        if st.button("Load", key="finance_load_pbi", disabled=not configured):
            with st.spinner("Loading"):
                try:
                    st.session_state["finance_pbi"] = PowerBISource().load()
                except Exception as error:
                    st.session_state.pop("finance_pbi", None)
                    st.error(error_message(error))
        return st.session_state.get("finance_pbi")
    choice = st.selectbox("Workbook", [*SAMPLES, "Upload"], key="finance_workbook")
    if choice == "Upload":
        upload = st.file_uploader("Excel workbook", type=["xlsx"], key="finance_upload")
        if upload is None:
            return None
        source = ExcelSource(data=upload.getvalue(), filename=upload.name)
    else:
        source = ExcelSource(samples_dir() / SAMPLES[choice])
    try:
        return source.load()
    except Exception as error:
        st.error(error_message(error))
        return None


def _parameters(dataset: Dataset, kind: str) -> dict[str, str]:
    calc = Calculator(dataset)
    if kind == "trend":
        left, right = st.columns(2)
        segment = left.selectbox("Segment", calc.segments(), key="finance_segment")
        metric = right.selectbox(
            "Metric",
            TREND_METRICS,
            format_func=lambda m: METRICS[m],
            key="finance_metric",
        )
        return {"segment": segment, "metric": metric, "scenario": "Actual"}
    left, right = st.columns(2)
    if kind == "variance":
        periods = sorted(set(calc.periods("Actual")) & set(calc.periods("Budget")))
        scenario = "Actual"
    else:
        scenario = right.selectbox("Scenario", ["Actual", "Budget"], key="finance_scenario")
        periods = calc.periods(scenario)
    if not periods:
        st.info("No periods available for this selection.")
        return {}
    period = left.selectbox("Period", periods, index=len(periods) - 1, key="finance_period")
    return {"period": period, "scenario": scenario}


def readable(formula: str, analysis: Analysis) -> str:
    names = {f.id: f.label for f in analysis.figures}
    names.update({fact.id: fact.citation.rsplit(":", 1)[-1] for fact in analysis.facts})
    for key in sorted(names, key=len, reverse=True):
        formula = formula.replace(key, names[key])
    return formula


def show_issues(analysis: Analysis) -> None:
    data_issues = [i for i in analysis.issues if i.kind != "not_calculated"]
    omitted = [i for i in analysis.issues if i.kind == "not_calculated"]
    if data_issues:
        st.warning(f"{len(data_issues)} data issues")
        st.dataframe(
            [
                {
                    "Issue": ISSUE_LABELS[i.kind],
                    "Detail": i.detail,
                    "Source": ", ".join(i.citations),
                }
                for i in data_issues
            ],
            hide_index=True,
            width="stretch",
        )
    if omitted:
        with st.expander(f"Not calculated ({len(omitted)})"):
            for issue in omitted:
                st.text(issue.detail)


def finding_references(figure_ids: list[str], analysis: Analysis) -> str:
    figures = analysis.figure_map()
    cited = [figures[i] for i in figure_ids if i in figures]
    if not cited:
        return ""
    names = [METRICS.get(f.metric, f.metric) for f in cited]
    scopes = {(f.segment, f.period) for f in cited}
    if len(scopes) == 1 and len(set(names)) == len(names):
        segment, period = scopes.pop()
        return f"{segment} {period}: " + " · ".join(names)
    return " · ".join(f.label for f in cited)


def dataset_signature(dataset: Dataset) -> str:
    return f"{dataset.provider}|{dataset.name}|{dataset.sha256}|{len(dataset.facts)}"


def show_analysis(analysis: Analysis) -> None:
    narrative = analysis.narrative
    reviewer = "Foundry agent" if narrative and narrative.reviewer == "foundry-agent" else "Rules"
    st.caption(f"{analysis.dataset} · Narrative: {reviewer}")
    show_issues(analysis)
    if narrative is not None:
        st.subheader("Findings")
        if narrative.summary:
            st.write(narrative.summary)
        for finding in narrative.findings:
            references = finding_references(finding.figure_ids, analysis)
            suffix = f"  \n  :gray[{references}]" if references else ""
            st.markdown(f"- {finding.statement}{suffix}")
    st.subheader("Figures")
    order = {
        segment: index
        for index, segment in enumerate(sorted({f.segment for f in analysis.figures}))
    }
    order[ALL] = len(order) + 1
    figures = sorted(analysis.figures, key=lambda f: (order[f.segment], f.period))
    st.dataframe(
        [{"Figure": f.label, "Value": f.display} for f in figures],
        hide_index=True,
        width="stretch",
    )
    with st.expander("Calculation details"):
        st.dataframe(
            [
                {
                    "Figure": f.label,
                    "Formula": readable(f.formula, analysis),
                    "Source": ", ".join(resolve_cells(analysis, f.id)),
                }
                for f in figures
            ],
            hide_index=True,
            width="stretch",
        )
        if figures:
            selected = st.selectbox(
                "Trace a figure",
                [f.id for f in figures],
                format_func=lambda i: analysis.figure_map()[i].label,
                key="finance_trace",
            )
            figure = analysis.figure_map()[selected]
            st.markdown(f"**{figure.label}** · {figure.display}")
            st.code(readable(figure.formula, analysis), language=None)
            facts = analysis.fact_map()
            cells = resolve_cells(analysis, figure.id)
            st.dataframe(
                [
                    {
                        "Source": fact.citation,
                        "Scenario": fact.scenario,
                        "Period": fact.period,
                        "Segment": fact.segment,
                        "Account": fact.account,
                        "Amount": f"{fact.amount:,}",
                        "Currency": fact.currency,
                    }
                    for fact in facts.values()
                    if fact.citation in cells
                ],
                hide_index=True,
                width="stretch",
            )
        st.caption(f"{len(analysis.facts)} source values · {analysis.id}")
    with st.expander("Export"):
        st.download_button(
            "Download JSON",
            json.dumps(analysis.model_dump(mode="json"), indent=2),
            file_name=f"{analysis.id}.json",
            mime="application/json",
        )


def _default_reviewer() -> str:
    return "foundry" if os.getenv("FOUNDRY_PROJECT_ENDPOINT", "").strip() else "rules"


def analyze_view() -> None:
    dataset = _dataset()
    if dataset is None:
        st.session_state.pop("finance_analysis_result", None)
        return
    st.caption(f"{dataset.provider} · {dataset.name} · {len(dataset.facts)} values")
    kind = st.selectbox(
        "Analysis", list(ANALYSES), format_func=ANALYSES.get, key="finance_analysis"
    )
    parameters = _parameters(dataset, kind)
    with st.expander("Processing options"):
        reviewer = st.selectbox(
            "Narrative",
            list(REVIEW_LABELS),
            index=list(REVIEW_LABELS).index(_default_reviewer()),
            format_func=REVIEW_LABELS.get,
            key="finance_reviewer",
        )
    signature = (dataset_signature(dataset), kind, sorted(parameters.items()), reviewer)
    if st.session_state.get("finance_signature") != signature:
        st.session_state.pop("finance_analysis_result", None)
        st.session_state["finance_signature"] = signature
    if st.button("Calculate", type="primary", disabled=not parameters):
        with st.spinner("Calculating"):
            try:
                analysis = run_analysis(dataset, kind, parameters)
                if reviewer == "foundry":
                    from workshop_lab.finance.agent import review_with_agent

                    analysis = review_with_agent(analysis)
                else:
                    from workshop_lab.finance.agent import review_with_rules

                    analysis = review_with_rules(analysis)
                st.session_state["finance_analysis_result"] = analysis
            except Exception as error:
                st.session_state.pop("finance_analysis_result", None)
                st.error(error_message(error))
    analysis = st.session_state.get("finance_analysis_result")
    if analysis is not None:
        st.divider()
        show_analysis(analysis)


def context_view() -> None:
    configured = bool(os.getenv("KB_MCP_ENDPOINT", "").strip())
    st.caption("Knowledge base · configured" if configured else "Knowledge base · not configured")
    query = st.text_input("Question", key="finance_context_query")
    if st.button(
        "Search",
        type="primary",
        disabled=not configured or not query.strip(),
        key="finance_search",
    ):
        with st.spinner("Searching"):
            try:
                st.session_state["finance_passages"] = FoundryIQContext().retrieve(query)
            except Exception as error:
                st.session_state.pop("finance_passages", None)
                st.error(error_message(error))
    passages = st.session_state.get("finance_passages")
    if passages is not None:
        if not passages:
            st.info("No passages returned.")
        for passage in passages:
            st.caption(passage.citation)
            st.text(passage.text)


def main() -> None:
    load_dotenv()
    st.set_page_config(page_title="Finance analysis", layout="wide")
    st.title("Finance analysis")
    analyze, context = st.tabs(["Analyze", "Knowledge base"])
    with analyze:
        analyze_view()
    with context:
        context_view()


if __name__ == "__main__":
    main()
