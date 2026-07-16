from eka.eval.dataset import EvalQuestion
from eka.eval.metrics import correctness, retrieval_metrics
from eka.ingest.chunker import Chunk


def _chunk(doc_id: str, heading: str, text: str) -> Chunk:
    return Chunk(id=f"{doc_id}::c0", doc_id=doc_id, ord=0, text=text,
                 heading=heading, page_start=None, page_end=None,
                 meta={"title": doc_id})


def test_retrieval_metrics_recall_mrr_ndcg():
    targets = [
        {"doc_id": "a", "sections": ["accrual"]},
        {"doc_id": "b", "sections": ["approval"]},
    ]
    ranked = [
        _chunk("x", "Noise", "irrelevant"),
        _chunk("a", "Accrual", "employees accrue days"),
        _chunk("a", "Accrual", "duplicate of the same target"),
        _chunk("b", "Approval", "director approves trips"),
    ]
    m = retrieval_metrics(targets, ranked, k=5)
    assert m["recall_at_k"] == 1.0
    assert m["mrr"] == 0.5                    # first relevant at rank 2
    assert m["full_evidence"] is True
    assert 0 < m["ndcg_at_k"] < 1.0           # duplicate earns no extra gain


def test_retrieval_metrics_miss():
    targets = [{"doc_id": "a", "sections": ["accrual"]}]
    ranked = [_chunk("x", "Noise", "nothing")]
    m = retrieval_metrics(targets, ranked, k=5)
    assert m["recall_at_k"] == 0.0 and m["mrr"] == 0.0 and not m["full_evidence"]


def _q(**kw) -> EvalQuestion:
    base = dict(id="t", category="direct", question="?")
    base.update(kw)
    return EvalQuestion(**base)


def test_correctness_rubric():
    q = _q(required_facts=["350", "per calendar year"], forbidden_facts=["$200"])
    assert correctness(q, "answered", "The stipend is $350 per calendar year.")[0] == 2
    assert correctness(q, "answered", "The stipend is $350.")[0] == 1
    assert correctness(q, "answered", "It is a one-time $200 stipend.")[0] == 0
    assert correctness(q, "abstained", "")[0] == 0  # over-refusal

    unanswerable = _q(should_answer=False)
    assert correctness(unanswerable, "abstained", "cannot answer")[0] == 2
    assert correctness(unanswerable, "answered", "confident nonsense")[0] == 0
