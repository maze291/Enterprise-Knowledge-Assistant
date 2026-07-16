"""Small, testable presentation rules for the Streamlit interface."""

from dataclasses import dataclass


@dataclass(frozen=True)
class DecisionNotice:
    kind: str
    title: str
    detail: str


def decision_notice(result, threshold: float | None) -> DecisionNotice:
    """Explain the gate that actually produced the answer status."""
    if result.status == "answered":
        count = len(result.citations)
        noun = "passage" if count == 1 else "passages"
        return DecisionNotice(
            "answered",
            "Answered from the document set",
            f"Evidence support {result.support:.2f}; {count} cited {noun} used.",
        )

    reason = result.trace.get("final", {}).get("abstention_reason", "")
    if reason == "evidence_below_threshold":
        cutoff = "the configured cutoff" if threshold is None else f"the {threshold:.2f} cutoff"
        detail = f"Evidence support {result.support:.2f} did not reach {cutoff}."
    elif reason == "answerability_focus_not_co_located":
        detail = (
            f"The passages scored {result.support:.2f} for relevance, but none contained "
            "the specific requirement or fact asked for."
        )
    elif reason == "ambiguous_question":
        detail = "The question is too broad to match one specific policy passage."
    elif reason == "no_accessible_evidence":
        detail = "No accessible passage matched the question."
    elif reason == "model_provider_abstention":
        detail = "The configured generator declined to answer from the retrieved passages."
    elif reason == "no_extractive_units_selected":
        detail = "Relevant passages were retrieved, but none contained a usable answer sentence."
    else:
        detail = "The retrieved evidence did not pass the answerability checks."
    return DecisionNotice("abstained", "No supported answer", detail)
