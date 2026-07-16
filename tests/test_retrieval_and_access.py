from eka.config import IMPROVED
from eka.index.generations import GenerationManager
from eka.index.retriever import retrieve
from eka.index.store import build_index, index_exists, load_index


def test_access_filter_hides_restricted_doc_from_employees(fixture_index):
    ret = retrieve(fixture_index, "What is the top of salary band E5?", "employee", IMPROVED)
    assert all(c.chunk.doc_id != "pol-b" for c in ret.pool), \
        "hr-restricted chunks must never enter the candidate pool for employees"
    assert ret.filtered_out > 0


def test_access_filter_allows_hr_role(fixture_index):
    ret = retrieve(fixture_index, "What is the top of salary band E5?", "hr", IMPROVED)
    assert any(c.chunk.doc_id == "pol-b" for c in ret.candidates)


def test_hybrid_retrieval_finds_exact_error_code(fixture_index):
    ret = retrieve(fixture_index, "What does error WGT-4040 mean?", "employee", IMPROVED)
    assert ret.candidates
    assert ret.candidates[0].chunk.doc_id == "guide-e"


def test_version_aware_downranks_superseded(fixture_index):
    ret = retrieve(fixture_index, "How much is the widget stipend?", "employee", IMPROVED)
    docs_in_order = [c.chunk.doc_id for c in ret.candidates]
    assert "pol-w-v2" in docs_in_order
    if "pol-w-v1" in docs_in_order:
        assert docs_in_order.index("pol-w-v2") < docs_in_order.index("pol-w-v1")


def test_active_generation_pointer_preserves_search_behavior(tmp_path):
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    (corpus / "software.md").write_text(
        """---
doc_id: nasa:npr:7150-2d
title: NASA Software Engineering Requirements
content_hash: aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
status: current
audience: [all]
---
# Software Requirements
## Responsibilities
Requirement SWE-002 says the Office of the Chief Engineer leads the software engineering initiative.
""",
        encoding="utf-8",
    )
    (corpus / "travel.md").write_text(
        """---
doc_id: nasa:npr:9710-1
title: General Travel Requirements
content_hash: bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
status: current
audience: [all]
---
# Travel
## Authorization
Official travel requires an approved authorization.
""",
        encoding="utf-8",
    )
    root = tmp_path / "index"
    manager = GenerationManager(root, "heading")
    expected = [
        {"source_id": "nasa:npr:7150-2d", "content_hash": "a" * 64},
        {"source_id": "nasa:npr:9710-1", "content_hash": "b" * 64},
    ]
    manifest = manager.stage(
        lambda staging: build_index("heading", corpus_dir=corpus, out_dir=staging),
        source_snapshot="fixture", documents=expected,
        config={"profile": "nasa"}, generation_id="g-search",
    )
    manager.activate(manifest["generation_id"])
    assert index_exists("heading", root=root)
    index = load_index("heading", root=root)
    ret = retrieve(index, "What does SWE-002 require?", "employee", IMPROVED)
    assert ret.candidates[0].chunk.doc_id == "nasa:npr:7150-2d"


def test_exact_identifier_match_is_exposed_in_candidate_trace(fixture_index):
    ret = retrieve(fixture_index, "What does WGT-4040 mean?", "employee", IMPROVED)
    assert any(candidate.identifier_match > 0 for candidate in ret.pool)
    assert "identifier_match" in ret.pool[0].trace_row()
