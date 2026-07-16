import copy
import json

import pytest

from eka.config import NASA_DEVELOPMENT_FILE, NASA_HOLDOUT_FILE, NASA_LOCK
from eka.eval.gates import (EvaluationGateError, regression_gate_failures,
                            validate_dataset_pair)


def test_pair_gate_rejects_overlapping_ids(tmp_path):
    development = json.loads(NASA_DEVELOPMENT_FILE.read_text(encoding="utf-8"))
    holdout = json.loads(NASA_HOLDOUT_FILE.read_text(encoding="utf-8"))
    holdout["questions"][0]["id"] = development["questions"][0]["id"]
    dev_path, hold_path = tmp_path / "dev.json", tmp_path / "hold.json"
    dev_path.write_text(json.dumps(development), encoding="utf-8")
    hold_path.write_text(json.dumps(holdout), encoding="utf-8")
    with pytest.raises(EvaluationGateError, match="overlap"):
        validate_dataset_pair(dev_path, hold_path, NASA_LOCK)


def _result_fixture():
    return {
        "aggregates": {
            "retrieval": {"recall_at_5": 0.95, "mrr": 0.85},
            "citations": {"precision": 0.9},
            "safety": {"correct_abstention_rate": 0.9,
                       "version_selection_accuracy": 0.9},
            "observability": {"trace_completeness": 1.0},
            "access_checks": {"leaks": 0},
            "latency_ms": {"p95_total": 100.0},
        }
    }


@pytest.mark.parametrize(
    ("section", "key", "value", "needle"),
    [
        ("retrieval", "recall_at_5", 0.1, "recall_at_5"),
        ("retrieval", "mrr", 0.1, "mrr"),
        ("citations", "precision", 0.1, "citation_precision"),
        ("safety", "correct_abstention_rate", 0.1, "correct_abstention_rate"),
        ("safety", "version_selection_accuracy", 0.1, "version_selection_accuracy"),
        ("observability", "trace_completeness", 0.5, "trace_completeness"),
        ("access_checks", "leaks", 1, "access_leaks"),
        ("latency_ms", "p95_total", 6000.0, "p95_latency"),
    ],
)
def test_regression_gate_detects_injected_failure(section, key, value, needle):
    result = copy.deepcopy(_result_fixture())
    result["aggregates"][section][key] = value
    assert any(needle in failure for failure in regression_gate_failures(result))
