import json

import pytest

from eka.eval.external import export_review_jsonl, import_judgments


def _results():
    return {
        "dataset": {"dataset_id": "fixture"},
        "source_snapshot": "snapshot-1",
        "index_generation": "generation-1",
        "records": [{
            "id": "q1", "question": "Question?", "should_answer": True,
            "reference_answer": "Answer.", "status": "answered", "answer": "Answer [1].",
            "citations": [], "trace_id": "trace-1", "trace_summary": {"final": {}},
        }],
    }


def test_external_review_round_trip(tmp_path):
    review = tmp_path / "review.jsonl"
    judgments = tmp_path / "judgments.jsonl"
    destination = tmp_path / "imported.json"
    assert export_review_jsonl(_results(), review) == 1
    judgments.write_text(json.dumps({
        "question_id": "q1", "source_snapshot": "snapshot-1",
        "trace_id": "trace-1", "score": 2, "notes": "supported",
    }) + "\n", encoding="utf-8")
    imported = import_judgments(review, judgments, destination, reviewer="human-fixture")
    assert imported["status"] == "completed"
    assert imported["judgments"][0]["reviewer"] == "human-fixture"


def test_external_review_rejects_unknown_snapshot(tmp_path):
    review = tmp_path / "review.jsonl"
    judgments = tmp_path / "judgments.jsonl"
    export_review_jsonl(_results(), review)
    judgments.write_text(json.dumps({
        "question_id": "q1", "source_snapshot": "wrong",
        "trace_id": "trace-1", "score": 2,
    }) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Snapshot mismatch"):
        import_judgments(review, judgments, tmp_path / "out.json", reviewer="fixture")
