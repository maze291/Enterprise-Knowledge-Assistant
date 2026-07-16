"""Retrieval: access filtering, dense/hybrid search, RRF fusion, heuristic
rerank, version downranking, and an evidence support score for abstention.

Pipeline (hybrid mode):
    access filter -> dense cosine + BM25 -> reciprocal-rank fusion ->
    term-coverage rerank -> superseded-version downrank -> top-k evidence

The support score feeding abstention rewards candidates that both sit close
in embedding space and actually contain the query's terms, with a penalty
when the rarest (highest-IDF) query term is missing, so questions about
topics the corpus never mentions score low even if generic vocabulary
overlaps.
"""

import time
from dataclasses import dataclass, field

import numpy as np

from ..config import DEFAULT_ROLE, ROLE_AUDIENCES, PipelineConfig
from ..ingest.chunker import Chunk, embed_text
from ..textutil import content_terms, index_tokens, stem_lite, term_weight
from .store import Index

RRF_K = 60


@dataclass
class Candidate:
    chunk: Chunk
    dense: float = 0.0
    sparse: float = 0.0
    rrf: float = 0.0
    coverage: float = 0.0
    score: float = 0.0
    identifier_match: float = 0.0

    def trace_row(self) -> dict:
        return {
            "chunk_id": self.chunk.id,
            "doc_id": self.chunk.doc_id,
            "directive_number": self.chunk.meta.get("directive_number", ""),
            "status": self.chunk.meta.get("status", ""),
            "heading": self.chunk.heading,
            "page_start": self.chunk.page_start,
            "label": self.chunk.label(),
            "dense": round(self.dense, 4),
            "sparse": round(self.sparse, 4),
            "rrf": round(self.rrf, 5),
            "coverage": round(self.coverage, 4),
            "score": round(self.score, 4),
            "identifier_match": round(self.identifier_match, 4),
        }


@dataclass
class Retrieval:
    candidates: list[Candidate]          # final ranked evidence
    pool: list[Candidate]                # scored candidate pool (for traces)
    support: float
    retrieval_ms: float
    role: str = DEFAULT_ROLE
    filtered_out: int = 0                # chunks hidden by access control
    reranking_ms: float = 0.0
    trace: dict = field(default_factory=dict)


def allowed_mask(index: Index, role: str) -> np.ndarray:
    audiences = ROLE_AUDIENCES.get(role, ROLE_AUDIENCES[DEFAULT_ROLE])
    return np.array([
        bool(audiences.intersection(c.meta.get("audience", ["all"])))
        for c in index.chunks
    ])


def _ranks(scores: np.ndarray) -> np.ndarray:
    order = np.argsort(-scores)
    ranks = np.empty(len(scores), dtype=np.int64)
    ranks[order] = np.arange(1, len(scores) + 1)
    return ranks


def coverage_score(query: str, cand: Candidate, idf: dict[str, float]) -> float:
    """Weighted fraction of query content terms present in the chunk, with two
    corrections that make the score meaningful for abstention:

    - The two rarest *corpus-known* query terms act as anchors: a chunk
      missing one is discounted (x0.6 each). Rarity uses the most common
      surface form (term or its stem), so a rare plural of a common word
      cannot masquerade as an anchor.
    - Query terms the corpus has never seen in any form suggest the topic
      itself is uncovered; their weight share discounts the score globally.
    """
    terms = content_terms(query)
    if not terms:
        return 0.0
    chunk_tokens = set(index_tokens(embed_text(cand.chunk)))

    def known_idf(t: str) -> float | None:
        vals = [idf[x] for x in (t, stem_lite(t)) if x in idf]
        return min(vals) if vals else None

    def in_chunk(t: str) -> bool:
        return t in chunk_tokens or stem_lite(t) in chunk_tokens

    num = den = unseen_w = 0.0
    known: list[tuple[float, str]] = []
    for t in terms:
        w = term_weight(t)
        den += w
        ki = known_idf(t)
        if ki is None:
            unseen_w += w
        else:
            known.append((ki, t))
        if in_chunk(t):
            num += w
    cov = num / den if den else 0.0
    for _, anchor in sorted(known, reverse=True)[:2]:
        if not in_chunk(anchor):
            cov *= 0.6
    cov *= 1.0 - 0.6 * (unseen_w / den if den else 0.0)
    return cov


def _support(c: Candidate) -> float:
    return 0.45 * max(c.dense, 0.0) + 0.55 * c.coverage


def retrieve(index: Index, query: str, role: str, cfg: PipelineConfig) -> Retrieval:
    t0 = time.perf_counter()
    mask = allowed_mask(index, role)
    filtered_out = int((~mask).sum())
    n = len(index.chunks)
    if n == 0 or not mask.any():
        ms = (time.perf_counter() - t0) * 1000
        return Retrieval([], [], 0.0, ms, role, filtered_out, 0.0, {
            "initial_candidate_count": n,
            "access_allowed_count": int(mask.sum()),
            "access_removed_count": filtered_out,
            "retrieval_method": cfg.retrieval,
            "pool_count": 0,
            "selected_count": 0,
        })

    qvec = index.embedder.embed([query])[0]
    dense = index.dense @ qvec
    dense = np.where(mask, dense, -1e9)

    if cfg.retrieval == "dense":
        order = np.argsort(-dense)[: cfg.top_k_retrieve]
        pool = [
            Candidate(chunk=index.chunks[i], dense=float(dense[i]), score=float(dense[i]))
            for i in order if mask[i]
        ]
        # Even the baseline reports coverage so support/abstention is comparable.
        for c in pool:
            c.coverage = coverage_score(query, c, index.bm25.idf)
        final = pool[: cfg.top_k_final]
    else:
        sparse = np.array(index.bm25.scores(index_tokens(query)))
        sparse = np.where(mask, sparse, -1e9)
        rrf = 1.0 / (RRF_K + _ranks(dense)) + 1.0 / (RRF_K + _ranks(sparse))
        rrf = np.where(mask, rrf, 0.0)
        pool_idx = np.argsort(-rrf)[: cfg.top_k_retrieve]
        pool = [
            Candidate(
                chunk=index.chunks[i],
                dense=float(max(dense[i], 0.0)),
                sparse=float(max(sparse[i], 0.0)),
                rrf=float(rrf[i]),
            )
            for i in pool_idx if mask[i] and rrf[i] > 0
        ]
        t_rerank = time.perf_counter()
        rrf_vals = np.array([c.rrf for c in pool])
        lo, hi = (rrf_vals.min(), rrf_vals.max()) if len(rrf_vals) else (0.0, 0.0)
        query_identifiers = {
            term for term in content_terms(query)
            if any(character.isdigit() for character in term) and "-" in term
        }
        for c in pool:
            c.coverage = coverage_score(query, c, index.bm25.idf)
            rrf_norm = (c.rrf - lo) / (hi - lo) if hi > lo else 1.0
            c.score = (0.65 * rrf_norm + 0.35 * c.coverage) if cfg.rerank else c.rrf
            if query_identifiers:
                candidate_tokens = set(index_tokens(embed_text(c.chunk)))
                c.identifier_match = sum(
                    1 for identifier in query_identifiers if identifier in candidate_tokens
                ) / len(query_identifiers)
                if cfg.rerank:
                    c.score += c.identifier_match
            if cfg.version_aware and c.chunk.meta.get("status") in {
                "superseded", "historical", "obsolete"
            }:
                c.score *= 0.5
        final = sorted(pool, key=lambda c: -c.score)[: cfg.top_k_final]
        reranking_ms = (time.perf_counter() - t_rerank) * 1000

    if cfg.retrieval == "dense":
        reranking_ms = 0.0

    support = max((_support(c) for c in final), default=0.0)
    ms = (time.perf_counter() - t0) * 1000
    return Retrieval(final, pool, support, ms, role, filtered_out, reranking_ms, {
        "initial_candidate_count": n,
        "access_allowed_count": int(mask.sum()),
        "access_removed_count": filtered_out,
        "retrieval_method": cfg.retrieval,
        "pool_count": len(pool),
        "selected_count": len(final),
        "reranking_applied": bool(cfg.rerank),
    })
