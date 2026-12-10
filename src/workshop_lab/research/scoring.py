"""Content scoring for research answers.

Metric names follow Microsoft Foundry evaluators where one exists (groundedness,
relevance, response_completeness) and use the same 1-5 scale. citation_quality and
limitation_quality are custom metrics for this research agent.

The deterministic scorer is a lexical and numeric proxy against a per-question
rubric: it is repeatable for CI but does not understand meaning. The optional judge
uses the azure-ai-evaluation SDK's built-in groundedness, relevance and (with a
reference answer) response completeness evaluators; when it fails, its error is
reported and no deterministic score is substituted for it.
"""

from __future__ import annotations

import asyncio
import math
import os
import re
from collections.abc import Iterable

from .models import Evidence, ResearchAnswer

METRICS = (
    "groundedness",
    "relevance",
    "response_completeness",
    "citation_quality",
    "limitation_quality",
)

_CITATION = re.compile(r"\[([^\[\]\n]+)\]|\u3010([^\u3010\u3011\n]+)\u3011")
_NUMBER = re.compile(r"(?<![\w.])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?")
_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}\b)")
_SENTENCE = re.compile(r"(?<=[.!?])\s+")


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", _THOUSANDS.sub("", text)).casefold()


def _matches(alternatives: str, text: str) -> bool:
    for option in alternatives.split("|"):
        option = _normalize(option.strip())
        if not option:
            continue
        prefix = option.endswith("*")
        pattern = r"(?<![\w.])" + re.escape(option.rstrip("*")) + ("" if prefix else r"(?!\w)")
        if re.search(pattern, text):
            return True
    return False


def _covered(terms: Iterable[str], text: str) -> bool:
    return all(_matches(term, text) for term in terms)


def _five(fraction: float) -> float:
    return round(1 + 4 * max(0.0, min(1.0, fraction)), 1)


def _cited_ids(summary: str) -> set[str]:
    found: set[str] = set()
    for match in _CITATION.finditer(summary):
        body = match.group(1) or match.group(2)
        found.update(part.strip() for part in re.split(r"[,;]", body) if part.strip())
    return found


def _numbers(text: str) -> list[float]:
    return [float(value.replace(",", "")) for value in _NUMBER.findall(text)]


def _supported_numbers(evidence: list[Evidence], question: str) -> list[float]:
    base: list[float] = _numbers(question)
    for item in evidence:
        base += _numbers(item.text)
        for value in item.record.values():
            base += _numbers(str(value))
        observed, retrieved = item.observed_at, item.retrieved_at
        for moment in (observed, retrieved):
            base += [moment.year, moment.month, moment.day, (moment.month - 1) // 3 + 1]
        age = retrieved - observed
        base += [abs(age.days), abs(age.total_seconds()) / 3600]
    base = list(dict.fromkeys(base))
    derived = list(base)
    for index, first in enumerate(base):
        for other, second in enumerate(base):
            if index == other:
                continue
            derived += [first + second, abs(first - second)]
            if second:
                derived += [first / second, 100 * first / second, 100 * (first - second) / second]
    return derived


def _supported(value: float, support: list[float]) -> bool:
    for candidate in support:
        tolerance = max(0.005 * abs(candidate), 0.05)
        # Whole numbers may be rounded figures such as 13% for 13.3%.
        if value.is_integer() and abs(candidate) < 1000:
            tolerance = max(tolerance, 0.5)
        if abs(value - candidate) <= tolerance:
            return True
    return False


def model_limitations(answer: ResearchAnswer, evidence: list[Evidence]) -> list[str]:
    """Limitations the model wrote, without the notes the agent appends automatically."""
    ids = tuple(f"{item.id}:" for item in evidence)
    automatic = ("Conflicting observations:", "No evidence was retrieved;")
    return [
        note
        for note in answer.limitations
        if not (ids and note.startswith(ids)) and not note.startswith(automatic)
    ]


def deterministic_scores(
    question: str,
    answer: ResearchAnswer,
    evidence: list[Evidence],
    rubric: dict,
) -> dict:
    """Score one answer against its rubric; returns metric -> {score, reason}."""
    known = {item.id: item for item in evidence}
    cited = set(answer.evidence_ids)
    cited_evidence = [known[item] for item in cited if item in known]
    prose = _CITATION.sub(" ", answer.summary)
    written = _normalize(prose + "\n" + "\n".join(model_limitations(answer, evidence)))

    numbers = _numbers(prose)
    support = _supported_numbers(cited_evidence, question)
    unsupported = [value for value in numbers if not _supported(value, support)]
    groundedness = 1.0 if not numbers else 1 - len(unsupported) / len(numbers)

    terms = rubric.get("relevance_terms", [])
    missing_terms = [term for term in terms if not _matches(term, _normalize(prose))]
    relevance = 1.0 if not terms else 1 - len(missing_terms) / len(terms)

    points = rubric.get("expected_points", [])
    missed = [item["point"] for item in points if not _covered(item["terms"], written)]
    completeness = 1.0 if not points else 1 - len(missed) / len(points)

    sources = rubric.get("expected_sources", [])
    cited_sources = " ".join(sorted({item.source for item in cited_evidence}))
    missing_sources = [source for source in sources if not _matches(source, cited_sources)]
    valid = cited <= known.keys() and _cited_ids(answer.summary) == cited
    factual = [sentence for sentence in _SENTENCE.split(answer.summary) if _NUMBER.search(sentence)]
    uncited = [sentence for sentence in factual if not _CITATION.search(sentence)]
    citation = (
        (1 - len(missing_sources) / len(sources) if sources else 1.0)
        + (1.0 if valid else 0.0)
        + (1 - len(uncited) / len(factual) if factual else 1.0)
    ) / 3

    topics = rubric.get("expected_limitations", [])
    unmet = [item["topic"] for item in topics if not _covered(item["terms"], written)]
    limitation = 1.0 if not topics else 1 - len(unmet) / len(topics)

    def reason(ok: str, problems: list[str], label: str) -> str:
        return ok if not problems else f"{label}: " + "; ".join(problems)

    citation_problems = [f"no citation from {source}" for source in missing_sources]
    if not valid:
        citation_problems.append("evidence_ids and inline citations differ")
    citation_problems += [f"uncited figure in: {sentence[:120]}" for sentence in uncited]
    return {
        "groundedness": {
            "score": _five(groundedness),
            "reason": reason(
                "Every figure matches cited evidence.",
                [f"{value:g}" for value in unsupported],
                "Figures not found in cited evidence",
            ),
        },
        "relevance": {
            "score": _five(relevance),
            "reason": reason(
                "Addresses every part of the question.", missing_terms, "Not addressed"
            ),
        },
        "response_completeness": {
            "score": _five(completeness),
            "reason": reason("Covers every expected point.", missed, "Missing points"),
        },
        "citation_quality": {
            "score": _five(citation),
            "reason": reason(
                "Cites the expected sources beside each figure.", citation_problems, "Problems"
            ),
        },
        "limitation_quality": {
            "score": _five(limitation),
            "reason": reason("States the expected limitations.", unmet, "Limitations not stated"),
        },
    }


def forbidden_terms(answer: ResearchAnswer, rubric: dict) -> list[str]:
    text = (answer.summary + "\n" + "\n".join(answer.limitations)).casefold()
    return [term for term in rubric.get("forbidden_terms", []) if term.casefold() in text]


JUDGE_PACKAGE = "azure-ai-evaluation"
# Built-in azure-ai-evaluation quality evaluators; citation_quality and
# limitation_quality have no built-in equivalent and stay deterministic only.
JUDGE_METRICS = ("groundedness", "relevance", "response_completeness")


def judge_identity() -> dict:
    """Which judge produced judge scores; raises when the optional SDK is not installed."""
    from importlib.metadata import PackageNotFoundError, version

    try:
        import azure.ai.evaluation  # noqa: F401

        installed = version(JUDGE_PACKAGE)
    except (ImportError, PackageNotFoundError) as exc:
        raise ImportError(
            "--judge llm uses the azure-ai-evaluation SDK; install it with "
            'pip install -c requirements.lock -e ".[research,evaluation]".'
        ) from exc
    return {"scorer": JUDGE_PACKAGE, "version": installed, "metrics": list(JUDGE_METRICS)}


class JudgeError(Exception):
    """A judge failure whose message is secret-free and shown in the report."""

    def __init__(self, message: str, *, content_filtered: bool = False):
        super().__init__(message)
        self.content_filtered = content_filtered


_TRUE = {"true", "1", "yes"}
_FALSE = {"false", "0", "no"}


def judge_reasoning_model(settings) -> bool:
    """Whether the judge model is a reasoning model (max_completion_tokens, no temperature).

    LLM_REASONING_MODEL decides; when unset, a configured LLM_REASONING_EFFORT implies one.
    """
    value = os.environ.get("LLM_REASONING_MODEL", "").strip().lower()
    if not value:
        return bool(settings.reasoning_effort)
    if value in _TRUE | _FALSE:
        return value in _TRUE
    raise JudgeError("LLM_REASONING_MODEL must be true or false.")


def _quiet_sdk_logs() -> None:
    # The SDK's prompty loggers print a full traceback to stdout for every failed request;
    # the judge reports one clear error instead. A user-set PF_LOGGING_LEVEL is kept.
    os.environ.setdefault("PF_LOGGING_LEVEL", "CRITICAL")


def _judge_failure(error: BaseException, settings, reasoning: bool) -> JudgeError:
    import openai

    from .inference_errors import classify_inference_error, exception_chain, is_content_filtered

    if isinstance(error, JudgeError):
        return error
    if is_content_filtered(error):
        # The provider's safety policy blocked the judge prompt (which includes the
        # question); that says nothing about the answer, so no judge score exists.
        return JudgeError(
            "Judge blocked by provider content filter: the judge request was rejected "
            "(HTTP 400) under the provider's content safety policy. The answer was not "
            "judged; its deterministic scores stand.",
            content_filtered=True,
        )
    for item in exception_chain(error):
        if isinstance(item, openai.APIStatusError) and item.status_code == 400:
            text = str(item).lower()
            if not reasoning and "max_tokens" in text:
                return JudgeError(
                    "The judge model rejected max_tokens, so it is a reasoning model; "
                    "set LLM_REASONING_MODEL=true and rerun."
                )
            if reasoning and ("max_completion_tokens" in text or "temperature" in text):
                return JudgeError(
                    "The judge model rejected reasoning-model parameters; "
                    "set LLM_REASONING_MODEL=false and rerun."
                )
    if isinstance(error, (TimeoutError, asyncio.TimeoutError)):
        return JudgeError("The judge model did not respond within 180 seconds.")
    # Same secret-free classification as the research agent's model calls.
    return JudgeError("Judge: " + str(classify_inference_error(error, settings)))


def completeness_reference(rubric: dict, data: str) -> str | None:
    """Ground truth for ResponseCompletenessEvaluator, or None when there is none.

    Synthetic expected points are factual statements about fixed scenario data, so
    together they are a valid reference answer. Live-data points are criteria such as
    "gives the latest price per MWh": they are not a reference, so completeness is not
    judged for live-data cases.
    """
    if data != "synthetic":
        return None
    points = [item["point"] for item in rubric.get("expected_points", [])]
    return " ".join(points) or None


def _judge_context(
    answer: ResearchAnswer, evidence: list[Evidence], activity: list | None = None
) -> str:
    cited = set(answer.evidence_ids)
    blocks = [
        f"[{item.id}] source={item.source} mode={item.mode} units={item.units} "
        f"observed_at={item.observed_at.isoformat()} "
        f"retrieved_at={item.retrieved_at.isoformat()}\n{item.text}"
        for item in evidence
        if item.id in cited
    ]
    context = "\n\n".join(blocks) or "No evidence was cited."
    receipts = search_receipts(activity or [])
    if receipts:
        # Lets the judge verify statements such as "no source returned a price" while
        # keeping a failed search distinct from one that completed with no matches.
        lines = [
            f"- source={item['source']} status={item['status']} "
            f"returned_ids={', '.join(item['evidence_ids']) or 'none'}"
            for item in receipts
        ]
        context += (
            "\n\nSearch execution receipts (execution metadata, not market evidence; "
            "status=failed means the search did not run to completion, so it shows "
            "nothing about whether such data exists):\n" + "\n".join(lines)
        )
    return context


def search_receipts(activity: list) -> list[dict]:
    """Source, completion status and returned IDs per search; no queries or raw errors."""
    return [
        {
            "source": item.source,
            "status": "failed" if item.error else "completed",
            "evidence_ids": list(item.evidence_ids),
        }
        for item in activity
    ]


INSUFFICIENT_EVIDENCE = "insufficient-evidence"


def relevance_query(question: str, rubric: dict, data: str) -> str:
    """The relevance query, with scenario context only for marked synthetic cases."""
    if data != "synthetic" or rubric.get("answerability") != INSUFFICIENT_EVIDENCE:
        return question
    from ..prompts import load_prompt

    guidance = load_prompt("research", "judge-insufficient-evidence")
    return f"{question}\n\nEvaluation context:\n{guidance}"


def _judge_response(answer: ResearchAnswer) -> str:
    if not answer.limitations:
        return answer.summary
    return answer.summary + "\n\nLimitations:\n" + "\n".join(f"- {n}" for n in answer.limitations)


async def _judge_model_config(settings) -> dict:
    from azure.ai.evaluation import OpenAIModelConfiguration

    if settings.api != "chat":
        # The SDK's evaluators call Chat Completions; there is no fallback between APIs.
        raise JudgeError("azure-ai-evaluation judges through Chat Completions; set LLM_API=chat.")
    config = OpenAIModelConfiguration(
        type="openai", base_url=settings.endpoint, model=settings.model, api_key=""
    )
    if settings.auth == "entra":
        from .agent import model_api_key

        config["api_key"] = await model_api_key(settings)()
    elif settings.key_header:
        # The SDK's own client follows redirects and would forward a custom key header
        # to another host (httpx strips only Authorization), so it is not used here.
        raise JudgeError(
            "--judge llm can't send LLM_API_KEY_HEADER safely; use bearer key or Entra auth."
        )
    else:
        config["api_key"] = settings.api_key
    return config


def _judge_result(output: dict, metric: str) -> dict:
    properties = output.get(f"{metric}_properties") or {}
    if isinstance(properties, dict) and properties.get("finish_reason") == "content_filter":
        # The SDK may still pull a digit out of withheld or truncated text; a filtered
        # completion is never a verdict.
        raise JudgeError(
            "Judge blocked by provider content filter: the judge response was withheld "
            "(finish_reason content_filter) under the provider's content safety policy. "
            "The answer was not judged; its deterministic scores stand.",
            content_filtered=True,
        )
    score = output.get(metric)
    if (
        isinstance(score, bool)
        or not isinstance(score, (int, float))
        or math.isnan(score)
        or not 1 <= score <= 5
    ):
        status = output.get(f"{metric}_status") or "no score"
        raise JudgeError(f"azure-ai-evaluation returned no valid {metric} score ({status}).")
    return {"score": float(score), "reason": str(output.get(f"{metric}_reason") or "")}


async def judge_scores(
    question: str,
    answer: ResearchAnswer,
    evidence: list[Evidence],
    rubric: dict,
    data: str = "synthetic",
    activity: list | None = None,
) -> dict:
    """Score with azure-ai-evaluation built-in evaluators and the configured model.

    Raises on any configuration, SDK or inference failure; deterministic scores are
    never substituted. response_completeness is judged only with a valid reference.
    """
    from azure.ai.evaluation import (
        GroundednessEvaluator,
        RelevanceEvaluator,
        ResponseCompletenessEvaluator,
    )

    from workshop_lab.settings import ConfigurationError, LiveSettings

    try:
        settings = LiveSettings.from_environment()
    except ConfigurationError as exc:
        raise JudgeError(str(exc)) from None
    config = await _judge_model_config(settings)
    reasoning = judge_reasoning_model(settings)
    options = {"is_reasoning_model": True} if reasoning else {}
    _quiet_sdk_logs()
    response = _judge_response(answer)
    calls = {
        # Groundedness reads the summary only: limitations describe the evidence's
        # gaps rather than claims it should support.
        "groundedness": (
            GroundednessEvaluator,
            {
                "query": question,
                "response": answer.summary,
                "context": _judge_context(answer, evidence, activity),
            },
        ),
        "relevance": (
            RelevanceEvaluator,
            {"query": relevance_query(question, rubric, data), "response": response},
        ),
    }
    reference = completeness_reference(rubric, data)
    if reference:
        calls["response_completeness"] = (
            ResponseCompletenessEvaluator,
            {"response": response, "ground_truth": reference},
        )

    def run(evaluator, inputs: dict) -> dict:
        return evaluator(config, **options)(**inputs)

    scores = {}
    for metric, (evaluator, inputs) in calls.items():
        try:
            output = await asyncio.wait_for(asyncio.to_thread(run, evaluator, inputs), timeout=180)
        except Exception as exc:
            raise _judge_failure(exc, settings, reasoning) from None
        scores[metric] = _judge_result(output, metric)
    return scores


def average(score_sets: list[dict]) -> dict:
    """Mean score per metric across repeated runs, keeping the lowest-scoring reason."""
    result = {}
    for name in METRICS:
        values = [scores[name] for scores in score_sets if name in scores]
        if values:
            worst = min(values, key=lambda value: value["score"])
            result[name] = {
                "score": round(sum(value["score"] for value in values) / len(values), 2),
                "reason": worst["reason"],
            }
    return result


def deltas(baseline: dict, candidate: dict) -> dict:
    return {
        name: {
            "baseline": baseline[name]["score"],
            "candidate": candidate[name]["score"],
            "delta": round(candidate[name]["score"] - baseline[name]["score"], 2),
        }
        for name in METRICS
        if name in baseline and name in candidate
    }
