import json
from pathlib import Path

import pytest

from eka.eval.gates import regression_gate_failures


@pytest.mark.retrieval_regression
def test_frozen_nasa_holdout_meets_quality_and_performance_gates():
    root = Path(__file__).resolve().parents[1]
    result = json.loads(
        (root / "results" / "nasa_holdout_improved.json").read_text(encoding="utf-8")
    )
    source_lock = json.loads(
        (root / "sources" / "nasa.lock.json").read_text(encoding="utf-8")
    )
    retrieval = result["aggregates"]["retrieval"]

    assert result["source_snapshot"] == source_lock["snapshot_id"]
    assert retrieval["recall_at_5"] >= 0.90
    assert retrieval["mrr"] >= 0.80
    assert retrieval["ndcg_at_5"] >= 0.85
    assert retrieval["full_evidence_rate"] >= 0.90
    assert regression_gate_failures(result) == []
