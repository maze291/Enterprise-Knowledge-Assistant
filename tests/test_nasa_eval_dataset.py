import json

from eka.config import NASA_DEVELOPMENT_FILE, NASA_HOLDOUT_FILE, NASA_LOCK
from eka.eval.dataset import load_dataset
from eka.eval.gates import validate_dataset_pair


def test_nasa_dataset_pair_matches_locked_snapshot():
    report = validate_dataset_pair(NASA_DEVELOPMENT_FILE, NASA_HOLDOUT_FILE, NASA_LOCK)
    assert report["development_count"] == 34
    assert report["holdout_count"] == 16
    assert report["source_snapshot"] == "nasa-nodis-procedural-2026-07-13"


def test_holdout_is_sealed_and_not_calibration_input():
    dev_meta, dev = load_dataset(NASA_DEVELOPMENT_FILE)
    hold_meta, holdout = load_dataset(NASA_HOLDOUT_FILE)
    assert dev_meta["calibration_allowed"] is True
    assert hold_meta["calibration_allowed"] is False
    assert {q.id for q in dev}.isdisjoint(q.id for q in holdout)


def test_nasa_dataset_has_adversarial_and_multi_document_coverage():
    _, dev = load_dataset(NASA_DEVELOPMENT_FILE)
    _, holdout = load_dataset(NASA_HOLDOUT_FILE)
    all_questions = dev + holdout
    assert sum(not q.should_answer for q in all_questions) >= 10
    assert sum(q.category == "multi_document" for q in all_questions) >= 6
    assert sum(q.version_case or q.authority_case for q in all_questions) >= 6


def test_dataset_snapshot_hash_is_literal_lock_hash():
    lock = json.loads(NASA_LOCK.read_text(encoding="utf-8"))
    for path in (NASA_DEVELOPMENT_FILE, NASA_HOLDOUT_FILE):
        payload = json.loads(path.read_text(encoding="utf-8"))
        assert payload["manifest_hash"] == lock["manifest_hash"]
