"""Local, explicitly human-governed configuration improvement.

Guidance is additive advice, never a replacement for the agent's immutable
safety instructions. Tool descriptions are annotations, not executable tools.
"""

import hashlib
import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from ..prompts import load_prompt
from .models import Evidence, ResearchResult, SourceStatus

BASELINE_DESCRIPTION = load_prompt("research", "baseline-tool-description")
_CATEGORIES = {"wrong_source", "missing_citation", "stale_data", "calculation_error", "other"}
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}\Z")


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _hash(value):
    return hashlib.sha256(_json(value).encode()).hexdigest()


def _identifier(value):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError("Invalid identifier.")
    return value


def _text(value, name, limit, *, empty=False):
    if not isinstance(value, str) or len(value) > limit or (not empty and not value.strip()):
        raise ValueError(
            f"{name} must be {'a' if not empty else 'an optional'} string within the length limit."
        )
    if "\x00" in value:
        raise ValueError(f"{name} contains a null character.")
    return value


def _terms(values, name):
    if not isinstance(values, list) or len(values) > 100:
        raise ValueError(f"{name} must be a list of at most 100 strings.")
    return list(dict.fromkeys(_text(value, name, 500) for value in values))


def _object(kind, **fields):
    return {
        "id": f"{kind}-{uuid4().hex}",
        "created_at": datetime.now(timezone.utc).isoformat(),
        **fields,
    }


class FrozenRegistry:
    """Fresh copies of reviewed evidence only; never accesses a live provider."""

    def __init__(self, snapshot, retrieval_limit=10):
        if type(retrieval_limit) is not int or not 1 <= retrieval_limit <= 10:
            raise ValueError("Frozen retrieval limit must be an integer from 1 to 10.")
        self._snapshot = json.loads(_json(snapshot))
        self._limit = retrieval_limit

    def search(self, source, query, limit=5):
        if type(limit) is not int or limit < 1:
            raise ValueError("Search limit must be a positive integer.")
        return [
            Evidence.model_validate(row)
            for row in self._snapshot["evidence"]
            if row["source"] == source
        ][: min(limit, self._limit, 10)]

    def statuses(self):
        return [SourceStatus.model_validate(row) for row in self._snapshot["sources"]]


class ImprovementStore:
    """Transactional immutable records with one explicitly selected active version."""

    def __init__(self, state_dir: Path):
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.state_dir / "improvement.sqlite"
        with self._transaction() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS records "
                "(id TEXT PRIMARY KEY, kind TEXT NOT NULL, body TEXT NOT NULL)"
            )
            db.execute("CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT)")
            if not db.execute("SELECT value FROM state WHERE key='active'").fetchone():
                baseline = {
                    "id": "baseline-v1",
                    "name": "Baseline",
                    "guidance": "",
                    "retrieval_limit": 5,
                    "tool_description": BASELINE_DESCRIPTION,
                    "schema_version": 1,
                }
                baseline["hash"] = _hash(baseline)
                self._put(db, "versions", baseline)
                db.execute("INSERT INTO state VALUES ('active', ?)", (baseline["id"],))
                db.execute("INSERT INTO state VALUES ('generation', '0')")

    @contextmanager
    def _transaction(self):
        db = sqlite3.connect(self.path, timeout=30)
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def _put(db, kind, value):
        db.execute("INSERT INTO records VALUES (?, ?, ?)", (value["id"], kind, _json(value)))
        return value

    @staticmethod
    def _get(db, identifier, kind):
        _identifier(identifier)
        row = db.execute(
            "SELECT body FROM records WHERE id=? AND kind=?", (identifier, kind)
        ).fetchone()
        if row is None:
            raise ValueError(f"Unknown {kind} identifier: {identifier}")
        value = json.loads(row[0])
        if (
            "hash" in value
            and _hash({k: v for k, v in value.items() if k != "hash"}) != value["hash"]
        ):
            raise ValueError("Immutable record hash mismatch.")
        return value

    @staticmethod
    def _list(db, kind):
        return [
            json.loads(row[0])
            for row in db.execute("SELECT body FROM records WHERE kind=? ORDER BY rowid", (kind,))
        ]

    @staticmethod
    def _state(db):
        return dict(db.execute("SELECT key, value FROM state"))

    def _run(self, trace_id):
        _identifier(trace_id)
        path = self.state_dir / "runs" / f"{trace_id}.json"
        if not path.is_file() or path.is_symlink():
            raise ValueError("Feedback requires an existing immutable successful run.")
        if path.resolve().parent != (self.state_dir / "runs").resolve():
            raise ValueError("Run path is outside the run store.")
        result = ResearchResult.model_validate_json(path.read_text(encoding="utf-8"))
        if result.trace_id != trace_id or not result.model_verified:
            raise ValueError("Feedback requires a matching successful verified run.")
        return result.model_dump(mode="json")

    def feedback(self, trace_id, rating, category, expected_behavior, notes=""):
        if type(rating) is not int or not 1 <= rating <= 5:
            raise ValueError("Rating must be an integer from 1 to 5.")
        if not isinstance(category, str) or category not in _CATEGORIES:
            raise ValueError("Unknown feedback category.")
        snapshot = self._run(trace_id)
        value = _object(
            "feedback",
            trace_id=trace_id,
            rating=rating,
            category=category,
            expected_behavior=_text(expected_behavior, "Expected behavior", 10000),
            notes=_text(notes, "Notes", 10000, empty=True),
            run_hash=_hash(snapshot),
            snapshot=snapshot,
        )
        value["hash"] = _hash(value)
        with self._transaction() as db:
            return self._put(db, "feedback", value)

    def curate(
        self,
        feedback_id,
        expected_evidence_ids,
        required_terms,
        forbidden_terms,
        split="evaluation",
    ):
        if split not in {"evaluation", "tuning"}:
            raise ValueError("Split must be evaluation or tuning.")
        expected = _terms(expected_evidence_ids, "Expected evidence IDs")
        required = _terms(required_terms, "Required terms")
        forbidden = _terms(forbidden_terms, "Forbidden terms")
        if set(term.casefold() for term in required) & set(term.casefold() for term in forbidden):
            raise ValueError("A term cannot be both required and forbidden.")
        with self._transaction() as db:
            feedback = self._get(db, feedback_id, "feedback")
            snapshot = feedback["snapshot"]
            if not set(expected) <= {row["id"] for row in snapshot["evidence"]}:
                raise ValueError("Expected evidence IDs must exist in the frozen run.")
            value = _object(
                "case",
                schema_version=1,
                version=1 + sum(c["feedback_id"] == feedback_id for c in self._list(db, "cases")),
                reviewed=True,
                feedback_id=feedback_id,
                trace_id=feedback["trace_id"],
                split=split,
                expected_behavior=feedback["expected_behavior"],
                expected_behavior_scored=False,
                expected_evidence_ids=expected,
                required_terms=required,
                forbidden_terms=forbidden,
                snapshot=snapshot,
            )
            value["hash"] = _hash(value)
            return self._put(db, "cases", value)

    def candidate(self, name, guidance, retrieval_limit=5, tool_description=BASELINE_DESCRIPTION):
        if type(retrieval_limit) is not int or not 1 <= retrieval_limit <= 10:
            raise ValueError("Retrieval limit must be an integer from 1 to 10.")
        value = _object(
            "candidate",
            schema_version=1,
            name=_text(name, "Name", 200),
            guidance=_text(guidance, "Additive guidance", 10000, empty=True),
            retrieval_limit=retrieval_limit,
            tool_description=_text(tool_description, "Tool annotation", 2000),
        )
        value["hash"] = _hash(value)
        with self._transaction() as db:
            return self._put(db, "versions", value)

    def _cases(self, db):
        # A new review supersedes the old review, including moves to the tuning split.
        latest = {}
        for case in self._list(db, "cases"):
            latest[case["feedback_id"]] = case
        return sorted(
            (
                self._get(db, case["id"], "cases")
                for case in latest.values()
                if case["split"] == "evaluation"
            ),
            key=lambda case: case["id"],
        )

    @staticmethod
    def _score(result, case):
        frozen = {row["id"]: row for row in case["snapshot"]["evidence"]}
        cited = set(result.answer.evidence_ids)
        returned = {row.id: row.model_dump(mode="json") for row in result.evidence}
        frozen_sources = {row["source"]: row for row in case["snapshot"]["sources"]}
        returned_sources = {row.source: row.model_dump(mode="json") for row in result.sources}
        grounded = (
            all(
                identifier in frozen and returned.get(identifier) == frozen[identifier]
                for identifier in cited
            )
            and all(
                identifier in frozen and row == frozen[identifier]
                for identifier, row in returned.items()
            )
            and len(returned) == len(result.evidence)
            and returned_sources == frozen_sources
        )
        from .scoring import deterministic_scores, forbidden_terms, model_limitations

        expected_sources = sorted(
            {frozen[identifier]["source"] for identifier in case["expected_evidence_ids"]}
        )
        rubric = {
            "expected_points": [
                {"point": term, "terms": [term]} for term in case["required_terms"]
            ],
            "expected_sources": expected_sources,
            "forbidden_terms": case["forbidden_terms"],
        }
        scores = deterministic_scores(
            case["snapshot"]["question"], result.answer, result.evidence, rubric
        )
        # The reviewer annotates expected points, not the question's topics.
        scores.pop("relevance")
        needs_limitations = bool(case["snapshot"]["answer"]["limitations"]) or any(
            not source["available"] for source in case["snapshot"]["sources"]
        )
        stated = bool(model_limitations(result.answer, result.evidence))
        scores["limitation_quality"] = (
            {"score": 5.0, "reason": "States limitations."}
            if stated or not needs_limitations
            else {"score": 1.0, "reason": "The reviewed answer needs limitations; none stated."}
        )
        checks = {
            "frozen_evidence": grounded,
            "forbidden_terms": not forbidden_terms(result.answer, rubric),
        }
        return {
            "checks": checks,
            "scores": scores,
            "score": round(sum(value["score"] for value in scores.values()) / len(scores), 2),
            "passed": all(checks.values()),
            "model_verified": result.model_verified,
            "grounded": grounded,
        }

    async def compare(self, candidate_id, runner=None):
        from .scoring import METRICS, deltas

        is_real = runner is None
        if is_real:
            from .agent import run_research

            runner = run_research
        with self._transaction() as db:
            state = self._state(db)
            baseline = self._get(db, state["active"], "versions")
            candidate = self._get(db, candidate_id, "versions")
            cases = self._cases(db)
        if not cases:
            raise ValueError("Comparison requires reviewed evaluation cases (not tuning cases).")
        rows = []
        for case in cases:
            row = {"case_id": case["id"], "case_hash": case["hash"]}
            for label, config in (("baseline", baseline), ("candidate", candidate)):
                try:
                    result = await runner(
                        case["snapshot"]["question"],
                        self.state_dir,
                        guidance=config["guidance"],
                        retrieval_limit=config["retrieval_limit"],
                        tool_description=config["tool_description"],
                        registry=FrozenRegistry(case["snapshot"], config["retrieval_limit"]),
                        persist=False,
                    )
                    result = ResearchResult.model_validate(result)
                    if result.question != case["snapshot"]["question"]:
                        raise ValueError("Runner changed the frozen case question.")
                    row[label] = self._score(result, case)
                except Exception as exc:
                    row[label] = {
                        "checks": dict.fromkeys(("frozen_evidence", "forbidden_terms"), False),
                        "scores": {},
                        "score": 0,
                        "passed": False,
                        "model_verified": False,
                        "grounded": False,
                        "error": type(exc).__name__,
                    }
            row["deltas"] = deltas(row["baseline"]["scores"], row["candidate"]["scores"])
            rows.append(row)
        regressions = [
            row["case_id"]
            for row in rows
            if any(
                passed and not row["candidate"]["checks"][check]
                for check, passed in row["baseline"]["checks"].items()
            )
            or any(change["delta"] < 0 for change in row["deltas"].values())
            or (row["baseline"]["scores"] and not row["candidate"]["scores"])
        ]
        metric_deltas = {}
        for metric in METRICS:
            values = [row["deltas"][metric]["delta"] for row in rows if metric in row["deltas"]]
            if values:
                metric_deltas[metric] = round(sum(values) / len(values), 2)
        improvements = [
            row["case_id"] for row in rows if row["candidate"]["score"] > row["baseline"]["score"]
        ]
        verified = is_real and all(
            row[label]["model_verified"] for row in rows for label in ("baseline", "candidate")
        )
        value = _object(
            "comparison",
            schema_version=1,
            baseline_id=baseline["id"],
            candidate_id=candidate["id"],
            baseline_hash=baseline["hash"],
            candidate_hash=candidate["hash"],
            baseline_generation=state["generation"],
            case_set_hash=_hash(cases),
            evaluation_kind="real-model-frozen-evidence" if is_real else "comparison-test-double",
            live_model_verified=verified,
            cases=rows,
            passed=sum(row["candidate"]["passed"] for row in rows),
            total=len(rows),
            baseline_score=round(sum(row["baseline"]["score"] for row in rows), 2),
            candidate_score=round(sum(row["candidate"]["score"] for row in rows), 2),
            metric_deltas=metric_deltas,
            regressions=regressions,
            improvements=improvements,
            limitations=[
                "Content scores (1-5) check the reviewer's expected terms, evidence and "
                "limitations lexically; they do not understand meaning.",
                "Frozen evidence does not evaluate live provider freshness or retrieval quality.",
                "Any metric that drops for a case is a regression.",
            ],
            valid=all(
                row[label]["grounded"] and "error" not in row[label]
                for row in rows
                for label in ("baseline", "candidate")
            )
            and (not is_real or verified),
        )
        value["hash"] = _hash(value)
        with self._transaction() as db:
            return self._put(db, "comparisons", value)

    @staticmethod
    def _approval(actor, approve):
        _text(actor, "Named human actor", 200)
        if approve is not True:
            raise ValueError("Explicit human approval is required.")

    def _activate(self, db, version, actor, action, comparison_id=None):
        state = self._state(db)
        event = _object(
            action,
            actor=actor.strip(),
            approved=True,
            action=action,
            from_version=state["active"],
            to_version=version,
            comparison_id=comparison_id,
        )
        event["hash"] = _hash(event)
        self._put(db, "promotions", event)
        db.execute("UPDATE state SET value=? WHERE key='active'", (version,))
        db.execute(
            "UPDATE state SET value=? WHERE key='generation'",
            (str(int(state["generation"]) + 1),),
        )
        return event

    def promote(self, candidate_id, comparison_id, actor, approve):
        self._approval(actor, approve)
        with self._transaction() as db:
            candidate = self._get(db, candidate_id, "versions")
            report = self._get(db, comparison_id, "comparisons")
            state = self._state(db)
            baseline = self._get(db, state["active"], "versions")
            if (
                report["candidate_id"] != candidate_id
                or report["candidate_hash"] != candidate["hash"]
                or report["baseline_id"] != baseline["id"]
                or report["baseline_hash"] != baseline["hash"]
                or report["baseline_generation"] != state["generation"]
                or report["case_set_hash"] != _hash(self._cases(db))
            ):
                raise ValueError("Stale or mismatched comparison; compare again.")
            if (
                report["evaluation_kind"] != "real-model-frozen-evidence"
                or not report["live_model_verified"]
                or not report["valid"]
                or report["total"] < 1
                or report["passed"] != report["total"]
                or report["regressions"]
                or report["candidate_score"] < report["baseline_score"]
            ):
                raise ValueError(
                    "Promotion requires a successful real-model comparison without regressions."
                )
            return self._activate(db, candidate_id, actor, "promotion", comparison_id)

    def rollback(self, version, actor, approve):
        self._approval(actor, approve)
        with self._transaction() as db:
            self._get(db, version, "versions")
            history = self._list(db, "promotions")
            if version != "baseline-v1" and not any(
                event["to_version"] == version for event in history
            ):
                raise ValueError("Rollback requires a previously active version.")
            return self._activate(db, version, actor, "rollback")

    def export(self):
        with self._transaction() as db:
            state = self._state(db)
            result = {
                "schema_version": 1,
                "active": self._get(db, state["active"], "versions"),
                "generation": int(state["generation"]),
                **{
                    kind: self._list(db, kind)
                    for kind in ("feedback", "cases", "versions", "comparisons", "promotions")
                },
            }
        result["runs"] = []
        run_dir = self.state_dir / "runs"
        if run_dir.is_dir():
            for path in sorted(run_dir.glob("*.json")):
                try:
                    result["runs"].append(self._run(path.stem))
                except (ValueError, OSError):
                    continue
        return result

    def status(self):
        return self.export()


def get_active_config(state_dir: Path) -> dict:
    store = ImprovementStore(state_dir)
    with store._transaction() as db:
        return store._get(db, store._state(db)["active"], "versions")
