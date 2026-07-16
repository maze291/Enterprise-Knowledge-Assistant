from eka.ingest.lifecycle import LifecycleManager, needs_index


class _Clock:
    def __init__(self):
        self.tick = 0

    def __call__(self):
        self.tick += 1
        return f"2026-07-13T10:00:{self.tick:02d}Z"


def _document(source_id, content_hash, status="current", stable_id=None):
    return {
        "source_id": source_id,
        "stable_document_id": stable_id or source_id,
        "content_hash": content_hash,
        "status": status,
    }


def _lock(*documents, snapshot="snapshot-1"):
    return {"snapshot_id": snapshot, "documents": list(documents), "failure_count": 0}


def _complete_success(manager, attempt, generation="g-1"):
    for item in attempt["documents"]:
        if item["disposition"] == "removed":
            continue
        manager.transition(attempt["attempt_id"], item["source_id"], "fetched")
        manager.transition(attempt["attempt_id"], item["source_id"], "parsed")
        manager.transition(attempt["attempt_id"], item["source_id"], "indexed")
    return manager.finish(attempt["attempt_id"], success=True, generation_id=generation)


def test_first_and_repeated_synchronization_without_duplicate_indexing(tmp_path):
    manager = LifecycleManager(tmp_path, "nasa", clock=_Clock())
    lock = _lock(
        _document("nasa:npr:1-a", "a" * 64),
        _document("nasa:npr:1", "b" * 64, "historical", "NPR-1"),
    )
    first = manager.begin(lock)
    assert {item["disposition"] for item in first["documents"]} == {"new"}
    historical = next(item for item in first["documents"] if item["source_status"] == "historical")
    assert historical["stage"] == "historical"
    assert needs_index(first, has_active_generation=False)
    _complete_success(manager, first)

    state = manager.state()
    assert state["active_generation_id"] == "g-1"
    assert all(item["last_successful_at"] for item in state["documents"].values())
    second = manager.begin(lock)
    assert all(item["disposition"] == "unchanged" for item in second["documents"])
    assert not needs_index(second, has_active_generation=True)
    manager.finish(second["attempt_id"], success=True, generation_id="g-1")
    assert manager.state()["active_generation_id"] == "g-1"


def test_updated_document_new_historical_version_and_force_rebuild(tmp_path):
    manager = LifecycleManager(tmp_path, "nasa", clock=_Clock())
    original = _lock(_document("nasa:npr:1-b", "a" * 64, stable_id="NPR-1"))
    _complete_success(manager, manager.begin(original))

    changed = _lock(
        _document("nasa:npr:1-b", "c" * 64, stable_id="NPR-1"),
        _document("nasa:npr:1-a", "a" * 64, "historical", "NPR-1"),
        snapshot="snapshot-2",
    )
    attempt = manager.begin(changed)
    dispositions = {item["source_id"]: item["disposition"] for item in attempt["documents"]}
    assert dispositions == {"nasa:npr:1-b": "updated", "nasa:npr:1-a": "new"}
    _complete_success(manager, attempt, "g-2")

    forced = manager.begin(changed, force_rebuild=True)
    assert all(item["disposition"] == "unchanged" for item in forced["documents"])
    assert needs_index(forced, has_active_generation=True)


def test_failures_preserve_last_successful_state_and_recover(tmp_path):
    manager = LifecycleManager(tmp_path, "nasa", clock=_Clock())
    initial = _lock(_document("nasa:npr:1-a", "a" * 64))
    _complete_success(manager, manager.begin(initial), "good-generation")
    before = manager.state_path.read_bytes()

    update = _lock(_document("nasa:npr:1-a", "b" * 64), snapshot="snapshot-2")
    failed = manager.begin(update)
    manager.transition(
        failed["attempt_id"], "nasa:npr:1-a", "failed",
        "parsing_failure", "ValueError: malformed document api_key=do-not-store",
    )
    manager.finish(
        failed["attempt_id"], success=False,
        failure_type="parsing_failure", failure_message="token=super-secret",
    )
    assert manager.state_path.read_bytes() == before
    failed_record = manager.attempt(failed["attempt_id"])
    assert failed_record["failure_type"] == "parsing_failure"
    assert "super-secret" not in failed_record["failure_message"]
    assert "do-not-store" not in failed_record["documents"][0]["failure_message"]

    recovery = manager.begin(update)
    assert recovery["documents"][0]["disposition"] == "updated"
    _complete_success(manager, recovery, "recovered-generation")
    state = manager.state()
    assert state["active_generation_id"] == "recovered-generation"
    assert state["documents"]["nasa:npr:1-a"]["content_hash"] == "b" * 64


def test_removed_document_is_retained_as_missing_after_success(tmp_path):
    manager = LifecycleManager(tmp_path, "nasa", clock=_Clock())
    original = _lock(
        _document("nasa:npr:1-a", "a" * 64),
        _document("nasa:npr:2-a", "b" * 64),
    )
    _complete_success(manager, manager.begin(original), "g-1")
    reduced = _lock(_document("nasa:npr:1-a", "a" * 64), snapshot="snapshot-2")
    attempt = manager.begin(reduced)
    removed = next(item for item in attempt["documents"] if item["source_id"] == "nasa:npr:2-a")
    assert removed["disposition"] == "removed"
    assert removed["stage"] == "missing"
    _complete_success(manager, attempt, "g-2")
    missing = manager.state()["documents"]["nasa:npr:2-a"]
    assert missing["source_status"] == "missing"
    assert missing["missing_at"]


def test_failure_taxonomy_and_attempt_history_are_durable(tmp_path):
    manager = LifecycleManager(tmp_path, "nasa", clock=_Clock())
    attempt = manager.begin(_lock(_document("nasa:npr:1-a", "a" * 64)))
    manager.transition(
        attempt["attempt_id"], "nasa:npr:1-a", "failed",
        "retrieval_failure", "locked source missing",
    )
    manager.finish(
        attempt["attempt_id"], success=False,
        failure_type="retrieval_failure", failure_message="locked source missing",
    )
    records = manager.attempts()
    assert len(records) == 1
    assert records[0]["status"] == "failed"
    assert records[0]["documents"][0]["failure_type"] == "retrieval_failure"
    assert not manager.state_path.exists()


def test_atomic_lifecycle_write_retries_transient_permission_error(tmp_path, monkeypatch):
    import eka.ingest.lifecycle as lifecycle

    real_replace = lifecycle.os.replace
    calls = {"count": 0}

    def flaky_replace(source, destination):
        calls["count"] += 1
        if calls["count"] < 3:
            raise PermissionError("fixture lock")
        return real_replace(source, destination)

    monkeypatch.setattr(lifecycle.os, "replace", flaky_replace)
    monkeypatch.setattr(lifecycle.time, "sleep", lambda _: None)
    manager = LifecycleManager(tmp_path, "nasa", clock=_Clock())
    attempt = manager.begin(_lock(_document("nasa:npr:1-a", "a" * 64)))
    assert manager.attempt(attempt["attempt_id"])["status"] == "running"
    assert calls["count"] == 3
