from eka.index.sparse import BM25
from eka.textutil import index_tokens

DOCS = [
    "the cat sat on the mat",
    "error WGT-4040 widget not found restart the widget service",
    "quarterly review of salary bands and compensation",
]


def _bm25():
    return BM25([index_tokens(d) for d in DOCS])


def test_bm25_ranks_matching_doc_highest():
    bm = _bm25()
    scores = bm.scores(index_tokens("WGT-4040 widget error"))
    assert scores[1] == max(scores)
    assert scores[0] == 0.0


def test_bm25_exact_code_token_matches():
    bm = _bm25()
    scores = bm.scores(index_tokens("what does WGT-4040 mean"))
    assert scores[1] > scores[2]


def test_bm25_unknown_terms_score_zero():
    bm = _bm25()
    assert all(s == 0.0 for s in bm.scores(index_tokens("zebra xylophone")))
