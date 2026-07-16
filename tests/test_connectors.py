import json
import zipfile
from io import BytesIO
from pathlib import Path
from urllib.parse import urlparse

import pytest
import yaml

from eka.connectors.models import SnapshotLockedError, content_sha256, deterministic_source_id
from eka.connectors.nasa import NASAConnector, load_manifest
from scripts.package_nasa_snapshot import build_snapshot_archive


def _entry(source_id="nasa:npr:1-a", filename="npr-1-a.html", status="current"):
    internal = "N_PR_0001_000A_" if status == "current" else "N_PR_0001_0000_"
    return {
        "source_id": source_id,
        "stable_document_id": "NPR-1",
        "directive_number": "NPR 1A" if status == "current" else "NPR 1",
        "title": "Fixture Directive",
        "source_url": (
            "https://nodis3.gsfc.nasa.gov/displayDir.cfm"
            if status == "current" else
            "https://nodis3.gsfc.nasa.gov/directive_history.cfm"
        ) + f"?Internal_ID={internal}&page_name=main",
        "content_url": f"https://nodis3.gsfc.nasa.gov/displayAll.cfm?Internal_ID={internal}&page_name=all",
        "local_source_filename": filename,
        "content_type": "text/html",
        "revision": "A" if status == "current" else "original",
        "status": status,
        "effective_date": "2024-01-01",
        "expiration_date": "2029-01-01",
        "responsible_office": "Test Office",
    }


def _write_manifest(path, entries):
    payload = {
        "schema_version": 1,
        "snapshot_id": "fixture-snapshot",
        "parser_version": "test-parser",
        "ingestion_config_version": "test-config",
        "documents": entries,
    }
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return path


class _Response(BytesIO):
    pass


class _Opener:
    def __init__(self, content_by_url):
        self.content_by_url = content_by_url
        self.calls = []

    def __call__(self, request, timeout):
        self.calls.append((request.full_url, timeout, request.get_method()))
        value = self.content_by_url[request.full_url]
        if isinstance(value, Exception):
            raise value
        return _Response(value)


def test_deterministic_source_identifiers_and_content_hashes():
    assert deterministic_source_id("NASA", "NPR 7150.2", "D") == "nasa:npr-7150-2:d"
    assert deterministic_source_id("NASA", "NPR 7150.2", "D") == deterministic_source_id(
        "NASA", "NPR 7150.2", "D"
    )
    assert content_sha256(b"same bytes") == content_sha256(b"same bytes")
    assert content_sha256(b"same bytes") != content_sha256(b"different")


def test_discovery_is_exactly_bounded_by_manifest(tmp_path):
    entries = [_entry(), _entry("nasa:npr:1", "npr-1-historical.html", "historical")]
    manifest = _write_manifest(tmp_path / "nasa.yaml", entries)
    connector = NASAConnector(manifest, opener=_Opener({}))
    assert [spec.source_id for spec in connector.discover()] == [item["source_id"] for item in entries]
    assert len(connector.discover()) == 2


def test_manifest_validation_rejects_duplicates_bad_hosts_and_cycles(tmp_path):
    duplicate = [_entry(), _entry()]
    path = _write_manifest(tmp_path / "duplicate.yaml", duplicate)
    with pytest.raises(ValueError, match="source_id"):
        load_manifest(path)

    bad_host = [_entry()]
    bad_host[0]["content_url"] = "https://example.com/not-nasa.pdf"
    path = _write_manifest(tmp_path / "host.yaml", bad_host)
    with pytest.raises(ValueError, match="approved NODIS host"):
        load_manifest(path)

    cycle = [_entry(), _entry("nasa:npr:2-a", "npr-2-a.html")]
    cycle[0]["supersedes"] = cycle[1]["source_id"]
    cycle[1]["supersedes"] = cycle[0]["source_id"]
    path = _write_manifest(tmp_path / "cycle.yaml", cycle)
    with pytest.raises(ValueError, match="cycle"):
        load_manifest(path)


def test_success_failure_and_lock_record(tmp_path):
    entries = [_entry(), _entry("nasa:npr:2-a", "npr-2-a.html")]
    entries[1]["content_url"] = (
        "https://nodis3.gsfc.nasa.gov/displayAll.cfm?Internal_ID=N_PR_0002_000A_&page_name=all"
    )
    manifest = _write_manifest(tmp_path / "nasa.yaml", entries)
    good = b"<!doctype html><html><body><p>approved content</p></body></html>"
    opener = _Opener({entries[0]["content_url"]: good,
                      entries[1]["content_url"]: OSError("temporary outage")})
    connector = NASAConnector(manifest, opener=opener, clock=lambda: "2026-07-13T10:00:00Z")
    lock = connector.sync(tmp_path / "raw", tmp_path / "nasa.lock.json")
    assert lock["document_count"] == 1
    assert lock["failure_count"] == 1
    assert lock["documents"][0]["content_hash"] == content_sha256(good)
    assert lock["failures"][0]["failure_type"] == "retrieval_failure"
    assert (tmp_path / "raw" / "npr-1-a.html").read_bytes() == good


def test_repeated_sync_is_noop_without_duplicate_or_refetch(tmp_path):
    entry = _entry()
    manifest = _write_manifest(tmp_path / "nasa.yaml", [entry])
    content = b"<!doctype html><html><body><p>stable</p></body></html>"
    first_opener = _Opener({entry["content_url"]: content})
    lock_path = tmp_path / "nasa.lock.json"
    raw = tmp_path / "raw"
    NASAConnector(manifest, opener=first_opener, clock=lambda: "2026-07-13T10:00:00Z").sync(
        raw, lock_path
    )
    locked_bytes = lock_path.read_bytes()

    second = NASAConnector(
        manifest, opener=_Opener({}), clock=lambda: "2026-07-14T10:00:00Z"
    ).sync(raw, lock_path)
    assert second["document_count"] == 1
    assert lock_path.read_bytes() == locked_bytes
    assert list(raw.iterdir()) == [raw / "npr-1-a.html"]


def test_locked_snapshot_restores_missing_source_without_mutating_lock(tmp_path):
    entry = _entry()
    manifest = _write_manifest(tmp_path / "nasa.yaml", [entry])
    content = b"<!doctype html><html><body><p>stable</p></body></html>"
    lock_path = tmp_path / "nasa.lock.json"
    raw = tmp_path / "raw"
    original = NASAConnector(
        manifest,
        opener=_Opener({entry["content_url"]: content}),
        clock=lambda: "2026-07-13T10:00:00Z",
    ).sync(raw, lock_path)
    locked_bytes = lock_path.read_bytes()
    (raw / entry["local_source_filename"]).unlink()

    opener = _Opener({entry["content_url"]: content})
    restored = NASAConnector(
        manifest, opener=opener, clock=lambda: "2026-07-14T10:00:00Z"
    ).sync(raw, lock_path)

    assert restored == original
    assert lock_path.read_bytes() == locked_bytes
    assert (raw / entry["local_source_filename"]).read_bytes() == content
    assert opener.calls == [(entry["content_url"], 60, "GET")]


def test_locked_snapshot_rejects_fetched_hash_mismatch_without_writing(tmp_path):
    entry = _entry()
    manifest = _write_manifest(tmp_path / "nasa.yaml", [entry])
    content = b"<!doctype html><html><body><p>first</p></body></html>"
    mismatch = b"<!doctype html><html><body><p>other</p></body></html>"
    lock_path = tmp_path / "nasa.lock.json"
    raw = tmp_path / "raw"
    NASAConnector(manifest, opener=_Opener({entry["content_url"]: content})).sync(
        raw, lock_path
    )
    locked_bytes = lock_path.read_bytes()
    target = raw / entry["local_source_filename"]
    target.unlink()

    with pytest.raises(SnapshotLockedError, match="hash does not match lock"):
        NASAConnector(
            manifest, opener=_Opener({entry["content_url"]: mismatch})
        ).sync(raw, lock_path)

    assert not target.exists()
    assert lock_path.read_bytes() == locked_bytes


def test_locked_snapshot_rejects_fetched_byte_size_mismatch_without_writing(tmp_path):
    entry = _entry()
    manifest = _write_manifest(tmp_path / "nasa.yaml", [entry])
    content = b"<!doctype html><html><body><p>stable</p></body></html>"
    lock_path = tmp_path / "nasa.lock.json"
    raw = tmp_path / "raw"
    NASAConnector(manifest, opener=_Opener({entry["content_url"]: content})).sync(
        raw, lock_path
    )
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    lock["documents"][0]["byte_size"] += 1
    lock_path.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
    locked_bytes = lock_path.read_bytes()
    target = raw / entry["local_source_filename"]
    target.unlink()

    with pytest.raises(SnapshotLockedError, match="byte size does not match lock"):
        NASAConnector(
            manifest, opener=_Opener({entry["content_url"]: content})
        ).sync(raw, lock_path)

    assert not target.exists()
    assert lock_path.read_bytes() == locked_bytes


def test_locked_snapshot_refuses_mutated_source_bytes(tmp_path):
    entry = _entry()
    manifest = _write_manifest(tmp_path / "nasa.yaml", [entry])
    content = b"<!doctype html><html><body><p>stable</p></body></html>"
    lock_path = tmp_path / "nasa.lock.json"
    raw = tmp_path / "raw"
    NASAConnector(manifest, opener=_Opener({entry["content_url"]: content})).sync(raw, lock_path)
    (raw / "npr-1-a.html").write_bytes(b"tampered")
    with pytest.raises(SnapshotLockedError, match="changed on disk"):
        NASAConnector(manifest, opener=_Opener({})).sync(raw, lock_path)


def test_pdf_validation_rejects_malformed_response(tmp_path):
    entry = _entry(filename="npr-1-a.pdf")
    entry["content_type"] = "application/pdf"
    entry["content_url"] = "https://nodis3.gsfc.nasa.gov/npg_img/N_PR_0001_000A_/N_PR_0001_000A_.pdf"
    manifest = _write_manifest(tmp_path / "nasa.yaml", [entry])
    connector = NASAConnector(manifest, opener=_Opener({entry["content_url"]: b"not a pdf"}))
    lock = connector.sync(tmp_path / "raw", tmp_path / "nasa.lock.json")
    assert lock["document_count"] == 0
    assert lock["failure_count"] == 1
    assert "not a PDF" in lock["failures"][0]["message"]


def test_checked_in_manifest_and_lock_are_bounded_and_complete():
    root = Path(__file__).resolve().parents[1]
    connector = NASAConnector(root / "sources" / "nasa.yaml", opener=_Opener({}))
    specs = connector.discover()
    assert len(specs) == 18
    assert sum(spec.status == "current" for spec in specs) == 15
    assert sum(spec.status == "historical" for spec in specs) == 3
    assert {urlparse(spec.source_url).hostname for spec in specs} == {"nodis3.gsfc.nasa.gov"}
    assert {urlparse(spec.content_url).hostname for spec in specs} == {"nodis3.gsfc.nasa.gov"}

    lock = json.loads((root / "sources" / "nasa.lock.json").read_text(encoding="utf-8"))
    assert lock["expected_document_count"] == lock["document_count"] == 18
    assert lock["failure_count"] == 0
    assert lock["manifest"] == "sources/nasa.yaml"
    assert lock["manifest_hash"] == content_sha256(
        (root / "sources" / "nasa.yaml").read_bytes()
    )
    assert {item["source_id"] for item in lock["documents"]} == {
        spec.source_id for spec in specs
    }
    assert all(len(item["content_hash"]) == 64 for item in lock["documents"])


def test_snapshot_archive_is_deterministic_and_contains_locked_bytes(tmp_path):
    entry = _entry()
    (tmp_path / "sources").mkdir()
    manifest = _write_manifest(tmp_path / "sources" / "nasa.yaml", [entry])
    content = b"<!doctype html><html><body><p>archived</p></body></html>"
    lock_path = tmp_path / "sources" / "nasa.lock.json"
    raw = tmp_path / "raw"
    NASAConnector(
        manifest, opener=_Opener({entry["content_url"]: content}),
        clock=lambda: "2026-07-13T10:00:00Z",
    ).sync(raw, lock_path)

    first = build_snapshot_archive(manifest, lock_path, raw, tmp_path / "first.zip")
    second = build_snapshot_archive(manifest, lock_path, raw, tmp_path / "second.zip")
    assert first["sha256"] == second["sha256"]
    assert (tmp_path / "first.zip").read_bytes() == (tmp_path / "second.zip").read_bytes()
    with zipfile.ZipFile(tmp_path / "first.zip") as archive:
        assert archive.read("corpus/nasa/raw/npr-1-a.html") == content
        metadata = json.loads(archive.read("SNAPSHOT-ARCHIVE.json"))
    assert metadata["snapshot_id"] == "fixture-snapshot"
    assert metadata["documents"][0]["content_hash"] == content_sha256(content)
