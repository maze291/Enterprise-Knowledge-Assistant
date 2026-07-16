from types import SimpleNamespace

from eka.ui import decision_notice


def _result(*, status="abstained", support=0.37, reason="", citations=()):
    return SimpleNamespace(
        status=status,
        support=support,
        citations=list(citations),
        trace={"final": {"abstention_reason": reason}},
    )


def test_focus_gate_does_not_claim_support_is_below_threshold():
    notice = decision_notice(
        _result(reason="answerability_focus_not_co_located"),
        threshold=0.34,
    )
    assert notice.kind == "abstained"
    assert "0.37" in notice.detail
    assert "specific requirement or fact" in notice.detail
    assert "below" not in notice.detail


def test_threshold_gate_reports_the_actual_arithmetic():
    notice = decision_notice(
        _result(support=0.31, reason="evidence_below_threshold"),
        threshold=0.34,
    )
    assert notice.detail == "Evidence support 0.31 did not reach the 0.34 cutoff."


def test_answer_notice_counts_citations():
    notice = decision_notice(
        _result(status="answered", support=0.82, citations=[1, 2]),
        threshold=0.34,
    )
    assert notice.kind == "answered"
    assert notice.detail == "Evidence support 0.82; 2 cited passages used."
