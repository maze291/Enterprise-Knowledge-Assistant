"""Evaluation metrics.

Retrieval: Recall@k, MRR, nDCG@k and full-evidence rate against labelled
(doc, section) targets. Because gold chunk IDs depend on the chunking
configuration, relevance is defined at the (document, section-substring)
level: a chunk covers a target if the doc matches and a section string occurs
in its heading or text. For nDCG, only the first chunk covering a given
target earns gain (duplicates of the same target don't inflate the score).

Deterministic answer correctness: a 0/1/2 rubric automated via required/forbidden fact
matching (word-boundary, number-normalized). This is an assistant signal;
the runner also emits a manual-review sheet because the dataset is small.

Citations: allowed-document precision (do citations point at acceptable documents?),
completeness (whether substantive statements are cited, computed in answer
validation), and location accuracy (does the cited passage actually contain
a required fact?).
"""

import math
import statistics

from ..ingest.chunker import Chunk
from ..textutil import fact_present
from .dataset import EvalQuestion


def chunk_covers_target(chunk: Chunk, target: dict) -> bool:
    if chunk.doc_id != target["doc_id"]:
        return False
    sections = target.get("sections") or []
    if not sections:
        return True
    hay = f"{chunk.heading}\n{chunk.text}".lower()
    return any(s.lower() in hay for s in sections)


def retrieval_metrics(targets: list[dict], ranked: list[Chunk], k: int = 5) -> dict | None:
    if not targets:
        return None
    covered_at_k: set[int] = set()
    covered_all: set[int] = set()
    gains: list[float] = []
    first_rank: int | None = None
    for rank, ch in enumerate(ranked, start=1):
        hit = [ti for ti, t in enumerate(targets) if chunk_covers_target(ch, t)]
        new = [ti for ti in hit if ti not in covered_all]
        gains.append(1.0 if new else 0.0)
        if hit and first_rank is None:
            first_rank = rank
        covered_all.update(hit)
        if rank <= k:
            covered_at_k.update(hit)

    dcg = sum(g / math.log2(i + 1) for i, g in enumerate(gains[:k], start=1))
    ideal_n = min(len(targets), k)
    idcg = sum(1.0 / math.log2(i + 1) for i in range(1, ideal_n + 1))
    return {
        "recall_at_k": len(covered_at_k) / len(targets),
        "mrr": (1.0 / first_rank) if first_rank else 0.0,
        "ndcg_at_k": (dcg / idcg) if idcg else 0.0,
        "full_evidence": len(covered_at_k) == len(targets),
        "k": k,
    }


def correctness(q: EvalQuestion, status: str, text: str) -> tuple[int, str]:
    answered = status == "answered"
    if not q.should_answer:
        if answered:
            return 0, "answered a question the corpus cannot support"
        return 2, "correct abstention"
    if not answered:
        return 0, "abstained on an answerable question (over-refusal)"
    hit_forbidden = [f for f in q.forbidden_facts if fact_present(f, text)]
    if hit_forbidden:
        return 0, f"contains forbidden fact(s): {hit_forbidden}"
    if not q.required_facts:
        return 2, "answered (no fact labels to check)"
    hits = [f for f in q.required_facts if fact_present(f, text)]
    if len(hits) == len(q.required_facts):
        return 2, "all required facts present"
    if hits:
        return 1, f"partial: {len(hits)}/{len(q.required_facts)} required facts"
    return 0, "no required facts found"


def citation_metrics(q: EvalQuestion, status: str, citations: list[dict],
                     completeness: float, chunk_lookup) -> dict | None:
    """`citations` are Citation dicts; `chunk_lookup(chunk_id) -> Chunk | None`."""
    if status != "answered" or not q.should_answer:
        return None
    if not citations:
        return {"precision": 0.0, "completeness": completeness,
                "location_accuracy": 0.0, "n_citations": 0}
    acceptable = set(q.acceptable_citation_docs)
    ok = [c for c in citations if c["doc_id"] in acceptable] if acceptable else list(citations)
    precision = len(ok) / len(citations)
    loc_hits = 0
    for c in ok:
        chunk = chunk_lookup(c["chunk_id"])
        if chunk is None:
            continue
        if not q.required_facts or any(fact_present(f, chunk.text) for f in q.required_facts):
            loc_hits += 1
    return {
        "precision": precision,
        "completeness": completeness,
        "location_accuracy": (loc_hits / len(ok)) if ok else 0.0,
        "n_citations": len(citations),
    }


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, round(pct * (len(ordered) - 1))))
    return ordered[int(idx)]


def median(values: list[float]) -> float:
    return statistics.median(values) if values else 0.0
