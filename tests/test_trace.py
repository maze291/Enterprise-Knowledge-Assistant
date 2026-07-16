import json

from eka.observability.redaction import redact
from eka.observability.trace import DecisionTrace, query_hints


def test_query_hints_are_deterministic_and_caveated():
    hints = query_hints("What does NPR 7150.2D require for SWE-002?")
    assert hints["requested_identifiers"] == ["NPR 7150.2D", "SWE-002"]
    assert hints["interpretation_status"] == (
        "deterministic_surface_heuristic_not_guaranteed_truth"
    )


def test_trace_is_serializable_ordered_and_unique():
    first = DecisionTrace(question="  A   question? ", role="employee", config={})
    second = DecisionTrace(question="A question?", role="employee", config={})
    first.event("retrieval", "completed", {"count": 2})
    first.event(
        "generation", "answered", {"provider": "fixture"},
        event_type="model_generated_interpretation",
    )
    payload = first.finalize(
        status="answered", abstention_reason="",
        timings={"retrieval_ms": 1.0, "reranking_ms": 0.1,
                 "generation_ms": 2.0, "total_ms": 3.1},
    )
    assert first.trace_id != second.trace_id
    assert payload["query"]["normalized_question"] == "A question?"
    assert [event["sequence"] for event in payload["events"]] == [1, 2]
    assert payload["events"][1]["event_type"] == "model_generated_interpretation"
    json.dumps(payload)


def test_trace_save_is_atomic_and_redacts_secrets(tmp_path):
    trace = DecisionTrace(
        question="Use Bearer abcdefghijklmnopqrstuvwxyz",
        role="employee",
        config={"api_key": "sk-1234567890abcdefghijk"},
    )
    trace.section("diagnostics", {
        "authorization": "Bearer another-secret-value",
        "safe": "sk-1234567890abcdefghijk",
    })
    trace.finalize(status="abstained", abstention_reason="test", timings={})
    saved = trace.save(tmp_path)
    payload = json.loads(saved.read_text(encoding="utf-8"))
    serialized = json.dumps(payload)
    assert payload["config"]["api_key"] == "[REDACTED]"
    assert payload["diagnostics"]["authorization"] == "[REDACTED]"
    assert "sk-1234567890abcdefghijk" not in serialized
    assert "Bearer another-secret-value" not in serialized
    assert not list(tmp_path.glob(".*.json.*"))


def test_recursive_redaction_preserves_non_secret_shape():
    assert redact({"items": [{"token": "x", "count": 2}]}) == {
        "items": [{"token": "[REDACTED]", "count": 2}]
    }
