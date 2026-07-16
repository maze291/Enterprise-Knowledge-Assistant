import json

import numpy as np
import pytest

from eka.index.generations import GenerationManager, GenerationValidationError, file_sha256


def _documents():
    return [
        {"source_id": "nasa:npr:1-a", "content_hash": "a" * 64},
        {"source_id": "nasa:npr:2-a", "content_hash": "b" * 64},
    ]


def _builder(valid=True):
    def build(directory):
        payload = {
            "variant": "heading",
            "embedder": "fixture",
            "docs": [
                {"doc_id": "nasa:npr:1-a", "content_hash": "a" * 64},
                {"doc_id": "nasa:npr:2-a", "content_hash": "b" * 64},
            ],
            "chunks": [
                {"id": "nasa:npr:1-a::c000", "doc_id": "nasa:npr:1-a"},
                {"id": "nasa:npr:2-a::c000", "doc_id": "nasa:npr:2-a"},
            ],
        }
        (directory / "chunks.json").write_text(json.dumps(payload), encoding="utf-8")
        dense = np.ones((2 if valid else 1, 3), dtype=np.float64)
        np.save(directory / "dense.npy", dense)
    return build


def test_stage_validate_and_atomically_activate_generation(tmp_path):
    manager = GenerationManager(tmp_path, "heading", clock=lambda: "2026-07-13T10:00:00Z")
    manifest = manager.stage(
        _builder(), source_snapshot="snapshot-1", documents=_documents(),
        config={"profile": "nasa"}, generation_id="g-good",
    )
    assert manifest["document_count"] == 2
    assert manifest["chunk_count"] == 2
    assert manifest["vector_shape"] == [2, 3]
    assert manifest["files"]["chunks.json"]["sha256"] == file_sha256(
        tmp_path / "heading" / "generations" / "g-good" / "chunks.json"
    )
    pointer = manager.activate("g-good")
    assert pointer["generation_id"] == "g-good"
    assert manager.active_dir().name == "g-good"


def test_failed_generation_preserves_last_known_good_and_records_failure(tmp_path):
    manager = GenerationManager(tmp_path, "heading", clock=lambda: "2026-07-13T10:00:00Z")
    manager.stage(
        _builder(), source_snapshot="snapshot-1", documents=_documents(),
        config={}, generation_id="g-1",
    )
    manager.activate("g-1")
    pointer_before = manager.pointer_path.read_bytes()

    with pytest.raises(GenerationValidationError, match="shape"):
        manager.stage(
            _builder(valid=False), source_snapshot="snapshot-2", documents=_documents(),
            config={}, generation_id="g-bad",
        )
    assert manager.pointer_path.read_bytes() == pointer_before
    failure = json.loads(
        (tmp_path / "heading" / "failed" / "g-bad" / "failure.json").read_text(
            encoding="utf-8"
        )
    )
    assert failure["failure_type"] == "validation_failure"

    manager.stage(
        _builder(), source_snapshot="snapshot-2", documents=_documents(),
        config={}, generation_id="g-2",
    )
    manager.activate("g-2")
    assert manager.current()["generation_id"] == "g-2"


def test_indexing_failure_does_not_create_valid_generation(tmp_path):
    manager = GenerationManager(tmp_path, "heading")

    def fail(directory):
        raise RuntimeError("embedder failed token=must-not-leak")

    with pytest.raises(RuntimeError, match="embedder failed"):
        manager.stage(
            fail, source_snapshot="snapshot-1", documents=_documents(),
            config={}, generation_id="g-failed",
        )
    failure_path = tmp_path / "heading" / "failed" / "g-failed" / "failure.json"
    failure = json.loads(failure_path.read_text(encoding="utf-8"))
    assert failure["failure_type"] == "indexing_failure"
    assert "must-not-leak" not in failure["message"]
    assert manager.current() is None


def test_validation_rejects_wrong_document_set(tmp_path):
    manager = GenerationManager(tmp_path, "heading")
    expected = _documents() + [{"source_id": "nasa:npr:3-a", "content_hash": "c" * 64}]
    with pytest.raises(GenerationValidationError, match="document set mismatch"):
        manager.stage(
            _builder(), source_snapshot="snapshot-1", documents=expected,
            config={}, generation_id="g-incomplete",
        )
