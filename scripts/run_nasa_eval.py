"""Run development calibration and one sealed NASA holdout evaluation."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eka.config import (NASA_BASELINE, NASA_DEVELOPMENT_FILE, NASA_HOLDOUT_FILE,
                        NASA_IMPROVED, NASA_INDEX_DIR, NASA_LOCK, RESULTS_DIR)
from eka.eval.gates import regression_gate_failures, validate_dataset_pair
from eka.eval.runner import compare, run_suite, support_scan
from eka.index.store import load_index


def print_metrics(results: dict) -> None:
    metrics = results["aggregates"]
    retrieval = metrics["retrieval"]
    citations = metrics["citations"]
    safety = metrics["safety"]
    latency = metrics["latency_ms"]
    print(
        f"{results['config']['name']}: target-doc/section-Recall@5="
        f"{retrieval['recall_at_5']:.3f} "
        f"MRR={retrieval['mrr']:.3f} full-evidence={retrieval['full_evidence_rate']:.3f} "
        f"deterministic-answer-correctness="
        f"{metrics['answers']['answer_correctness']:.3f}"
    )
    print(
        f"allowed-document-citation-precision={citations['precision']:.3f} "
        f"citation-location-accuracy={citations['location_accuracy']:.3f} "
        f"completeness={citations['completeness']:.3f} "
        f"correct-abstention={safety['correct_abstention_rate']:.3f} "
        f"unsupported-answer={safety['unsupported_answer_rate']:.3f} "
        f"version-selection={safety['version_selection_accuracy']:.3f} "
        f"access-leaks={metrics['access_checks']['leaks']} median={latency['median_total']}ms "
        f"p95={latency['p95_total']}ms"
    )


def freeze_development_result(results: dict) -> None:
    results["calibration"] = {
        "threshold_frozen": True,
        "calibrated_only_on": "nasa-nodis-development-v1",
        "evidence_threshold": results["config"]["evidence_threshold"],
        "holdout_executed_during_calibration": False,
    }
    path = RESULTS_DIR / "nasa_development_improved.json"
    path.write_text(json.dumps(results, indent=1) + "\n", encoding="utf-8")


def require_frozen_calibration() -> dict:
    path = RESULTS_DIR / "nasa_development_improved.json"
    if not path.exists():
        raise SystemExit("Run development with --freeze-threshold before opening the holdout.")
    result = json.loads(path.read_text(encoding="utf-8"))
    calibration = result.get("calibration", {})
    if not calibration.get("threshold_frozen"):
        raise SystemExit("Development threshold is not frozen; holdout remains sealed.")
    if calibration.get("evidence_threshold") != NASA_IMPROVED.evidence_threshold:
        raise SystemExit("Configured threshold differs from the frozen development threshold.")
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=("development", "holdout"), default="development")
    parser.add_argument("--config", choices=("baseline", "improved", "both"), default="both")
    parser.add_argument("--calibrate", action="store_true")
    parser.add_argument("--freeze-threshold", action="store_true")
    parser.add_argument("--enforce-gates", action="store_true")
    args = parser.parse_args()

    integrity = validate_dataset_pair(NASA_DEVELOPMENT_FILE, NASA_HOLDOUT_FILE, NASA_LOCK)
    print(f"dataset integrity: {integrity}")
    if args.calibrate:
        index = load_index("heading", root=NASA_INDEX_DIR)
        for qid, answerable, score in support_scan(
            NASA_IMPROVED, index=index, dataset_path=NASA_DEVELOPMENT_FILE,
        ):
            print(f"{qid}\tanswerable={answerable}\tsupport={score:.4f}")
        return

    if args.split == "holdout":
        require_frozen_calibration()
        if args.config != "improved":
            raise SystemExit("The sealed holdout is run only with the frozen improved configuration.")
        result = run_suite(
            NASA_IMPROVED, index=load_index("heading", root=NASA_INDEX_DIR),
            dataset_path=NASA_HOLDOUT_FILE, result_name="nasa_holdout_improved",
            save_traces=True,
        )
        print_metrics(result)
        failures = regression_gate_failures(result)
        print(f"regression gates: {'PASS' if not failures else 'FAIL'} {failures}")
        if args.enforce_gates and failures:
            raise SystemExit(2)
        return

    configs = []
    if args.config in {"baseline", "both"}:
        configs.append((NASA_BASELINE, "fixed", "nasa_development_baseline"))
    if args.config in {"improved", "both"}:
        configs.append((NASA_IMPROVED, "heading", "nasa_development_improved"))
    results = {}
    for config, variant, name in configs:
        result = run_suite(
            config, index=load_index(variant, root=NASA_INDEX_DIR),
            dataset_path=NASA_DEVELOPMENT_FILE, result_name=name, save_traces=True,
        )
        results[config.name] = result
        print_metrics(result)
        if config is NASA_IMPROVED and args.freeze_threshold:
            freeze_development_result(result)
    if len(results) == 2:
        report = compare(results[NASA_BASELINE.name], results[NASA_IMPROVED.name])
        (RESULTS_DIR / "nasa_comparison.md").write_text(report, encoding="utf-8")


if __name__ == "__main__":
    main()
