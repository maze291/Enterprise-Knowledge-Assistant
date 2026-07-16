"""Okapi BM25 sparse retrieval.

Implemented directly (~50 lines) rather than pulled in as a dependency: the
corpus is small, and keeping it in-repo makes the hybrid retrieval behaviour
fully inspectable and testable. Sparse scoring is what preserves exact
terminology (product names, error codes, policy numbers) that dense
embeddings blur together.
"""

import math
from collections import Counter


class BM25:
    def __init__(self, docs_tokens: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.n_docs = len(docs_tokens)
        self.doc_len = [len(d) for d in docs_tokens]
        self.avg_len = (sum(self.doc_len) / self.n_docs) if self.n_docs else 0.0
        self.doc_freqs = [Counter(d) for d in docs_tokens]
        df: Counter = Counter()
        for d in docs_tokens:
            df.update(set(d))
        self.idf = {
            t: math.log((self.n_docs - c + 0.5) / (c + 0.5) + 1.0)
            for t, c in df.items()
        }

    def scores(self, query_tokens: list[str]) -> list[float]:
        out = [0.0] * self.n_docs
        for t in set(query_tokens):
            idf = self.idf.get(t)
            if idf is None:
                continue
            for i, freqs in enumerate(self.doc_freqs):
                f = freqs.get(t, 0)
                if not f:
                    continue
                denom = f + self.k1 * (1 - self.b + self.b * self.doc_len[i] / (self.avg_len or 1.0))
                out[i] += idf * f * (self.k1 + 1) / denom
        return out
