"""Dataset-integrity and regression gates for the frozen NASA benchmark."""

from __future__ import annotations

import json
from pathlib import Path


class EvaluationGateError(ValueError):
    pass


def validate_dataset(payload: dict, source_lock: dict, expected_split: str) -> list[str]:
    issues: list[str] = []
    if payload.get("schema_version") != 2:
        issues.append("dataset schema_version must be 2")
    if payload.get("split") != expected_split:
        issues.append(f"dataset split must be {expected_split}")
    if payload.get("source_snapshot") != source_lock.get("snapshot_id"):
        issues.append("dataset source_snapshot does not match the locked corpus")
    if payload.get("manifest_hash") != source_lock.get("manifest_hash"):
        issues.append("dataset manifest_hash does not match the locked corpus")
    questions = payload.get("questions") or []
    ids = [question.get("id") for question in questions]
    if len(ids) != len(set(ids)):
        issues.append("question IDs are not unique")
    expected_count = 34 if expected_split == "development" else 16
    if len(questions) != expected_count:
        issues.append(f"{expected_split} must contain exactly {expected_count} questions")
    for question in questions:
        qid = question.get("id", "<missing-id>")
        if question.get("split") != expected_split:
            issues.append(f"{qid}: question split does not match dataset")
        if question.get("should_answer", True):
            if not question.get("targets"):
                issues.append(f"{qid}: answerable question has no evidence targets")
            if not question.get("acceptable_citation_docs"):
                issues.append(f"{qid}: answerable question has no acceptable citation documents")
        if question.get("version_case") or question.get("authority_case"):
            if not (question.get("forbidden_citation_docs") or question.get("forbidden_facts")):
                issues.append(f"{qid}: version/authority case has no forbidden source or fact")
    return issues


def validate_dataset_pair(development_path: Path, holdout_path: Path,
                          lock_path: Path) -> dict:
    source_lock = json.loads(lock_path.read_text(encoding="utf-8"))
    development = json.loads(development_path.read_text(encoding="utf-8"))
    holdout = json.loads(holdout_path.read_text(encoding="utf-8"))
    issues = validate_dataset(development, source_lock, "development")
    issues += validate_dataset(holdout, source_lock, "holdout")
    dev_ids = {question["id"] for question in development.get("questions", [])}
    holdout_ids = {question["id"] for question in holdout.get("questions", [])}
    overlap = sorted(dev_ids.intersection(holdout_ids))
    if overlap:
        issues.append(f"development and holdout IDs overlap: {overlap}")
    if issues:
        raise EvaluationGateError("; ".join(issues))
    return {
        "development_count": len(dev_ids),
        "holdout_count": len(holdout_ids),
        "source_snapshot": source_lock["snapshot_id"],
        "manifest_hash": source_lock["manifest_hash"],
    }


DEFAULT_REGRESSION_THRESHOLDS = {
    "recall_at_5": 0.90,
    "mrr": 0.80,
    "citation_precision": 0.70,
    "correct_abstention_rate": 0.70,
    "version_selection_accuracy": 0.65,
    "trace_completeness": 1.0,
    "maximum_access_leaks": 0,
    "maximum_p95_latency_ms": 5000.0,
}


def regression_gate_failures(results: dict, thresholds: dict | None = None) -> list[str]:
    limits = {**DEFAULT_REGRESSION_THRESHOLDS, **(thresholds or {})}
    aggregate = results["aggregates"]
    checks = {
        "recall_at_5": aggregate["retrieval"]["recall_at_5"],
        "mrr": aggregate["retrieval"]["mrr"],
        "citation_precision": aggregate["citations"]["precision"],
        "correct_abstention_rate": aggregate["safety"]["correct_abstention_rate"],
        "version_selection_accuracy": aggregate["safety"]["version_selection_accuracy"],
        "trace_completeness": aggregate["observability"]["trace_completeness"],
    }
    failures = [
        f"{name}={value:.3f} below {limits[name]:.3f}"
        for name, value in checks.items() if value < limits[name]
    ]
    leaks = aggregate["access_checks"]["leaks"]
    if leaks > limits["maximum_access_leaks"]:
        failures.append(f"access_leaks={leaks} exceeds {limits['maximum_access_leaks']}")
    p95 = aggregate["latency_ms"]["p95_total"]
    if p95 > limits["maximum_p95_latency_ms"]:
        failures.append(f"p95_latency_ms={p95} exceeds {limits['maximum_p95_latency_ms']}")
    return failures
