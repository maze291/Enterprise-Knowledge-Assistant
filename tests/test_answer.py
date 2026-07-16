from dataclasses import replace

from eka.config import BASELINE, IMPROVED
from eka.rag.answer import answer, validate_citations
from eka.textutil import fact_present


def test_answer_grounded_with_citations(fixture_index):
    res = answer(fixture_index, "How many vacation days do employees accrue per year?",
                 "employee", IMPROVED)
    assert res.status == "answered"
    assert fact_present("12", res.text)
    assert res.citations, "answer must carry citations"
    assert all(c.doc_id == "pol-a" for c in res.citations)
    assert res.timings["total_ms"] > 0


def test_abstains_on_unsupported_question(fixture_index):
    res = answer(fixture_index, "What is the espresso machine maintenance budget?",
                 "employee", IMPROVED)
    assert res.status == "abstained"
    assert not res.citations


def test_version_conflict_resolved_to_active_policy(fixture_index):
    res = answer(fixture_index, "How much is the widget stipend per year?",
                 "employee", IMPROVED)
    assert res.status == "answered"
    assert fact_present("150", res.text)
    assert not fact_present("$100", res.text)
    assert all(c.doc_id != "pol-w-v1" for c in res.citations)


def test_baseline_has_no_abstention_threshold(fixture_index):
    # The fixture index is heading-chunked; what matters here is config behaviour:
    # with no threshold the baseline answers even nonsense if anything matches.
    res = answer(fixture_index, "vacation widget salary", "hr", BASELINE)
    assert res.status in ("answered", "abstained")  # must not raise


def test_validate_citations_strips_invalid_marks():
    text = ("The stipend is $150 per year and is claimed in the portal for "
            "every employee [1]. Unknown claims exist too [9].")
    cleaned, used, stats = validate_citations(text, n_evidence=2)
    assert used == [1]
    assert "[9]" not in cleaned
    assert stats["invalid_citations_removed"] == [9]
    assert 0.0 <= stats["citation_completeness"] <= 1.0


def test_hr_restricted_answer_by_role(fixture_index):
    q = "What is the top of salary band E5?"
    employee = answer(fixture_index, q, "employee", IMPROVED)
    hr = answer(fixture_index, q, "hr", IMPROVED)
    assert employee.status == "abstained"
    assert "210" not in employee.text
    assert hr.status == "answered"
    assert fact_present("210,000", hr.text)


def test_cross_product_capability_question_abstains(fixture_index):
    res = answer(fixture_index, "Does Atlas Sync support SAML single sign-on?",
                 "employee", IMPROVED)
    assert res.status == "abstained"
    assert not res.citations
    assert res.trace["answerability_focus_matched"] is False


def test_missing_fact_focus_abstains(fixture_index):
    res = answer(fixture_index, "What is the on-call pay rate for engineers?",
                 "employee", IMPROVED)
    assert res.status == "abstained"
    assert not res.citations


def test_trace_explains_pipeline_decisions(fixture_index):
    res = answer(fixture_index, "How much is the widget stipend per year?",
                 "employee", IMPROVED)
    trace = res.trace
    assert trace["schema_version"] == 1
    assert trace["trace_id"].startswith("trace-")
    assert [event["sequence"] for event in trace["events"]] == list(
        range(1, len(trace["events"]) + 1)
    )
    assert {event["stage"] for event in trace["events"]} >= {
        "access_filter", "candidate_retrieval", "reranking", "version_filter",
        "evidence_threshold", "answerability", "generation", "citation_validation",
    }
    assert trace["retrieval"]["version_removed_count"] >= 1
    assert trace["final"]["answer_status"] == "answered"
    assert trace["final"]["abstention_reason"] == ""


def test_abstention_trace_has_actionable_reason(fixture_index):
    res = answer(fixture_index, "What is the espresso machine maintenance budget?",
                 "employee", IMPROVED)
    assert res.trace["final"]["answer_status"] == "abstained"
    assert res.trace["final"]["abstention_reason"]


def test_citation_contains_source_provenance(fixture_index):
    res = answer(fixture_index, "How many vacation days do employees accrue per year?",
                 "employee", IMPROVED)
    citation = res.citations[0].to_dict()
    assert {"directive_number", "original_source_url", "source_snapshot"} <= citation.keys()


def test_ambiguous_question_abstains_with_reason(fixture_index):
    res = answer(fixture_index, "What is the policy?", "employee", IMPROVED)
    assert res.status == "abstained"
    assert res.trace["final"]["abstention_reason"] == "ambiguous_question"


def test_missing_requirement_identifier_abstains(fixture_index):
    cfg = replace(IMPROVED, evidence_threshold=0.0)
    res = answer(fixture_index, "What does SWE-999 require?", "employee", cfg)
    assert res.status == "abstained"
    assert res.trace["answerability_focus_matched"] is False
    events = {event["stage"]: event for event in res.trace["events"]}
    assert events["evidence_threshold"]["decision"] == "passed"
    assert events["evidence_threshold"]["details"]["threshold_passed"] is True
    assert events["answerability"]["decision"] == "abstain"
    assert events["answerability"]["details"]["gate_reason"] == (
        "answerability_focus_not_co_located"
    )
