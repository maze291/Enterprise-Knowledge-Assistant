"""Bounded NASA manifest connector and immutable snapshot locker.

The connector never follows links or crawls a site. Discovery is exactly the
ordered set declared in ``sources/nasa.yaml``.
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable
from urllib.parse import urlparse
from urllib.request import Request, urlopen

import yaml

from .base import DocumentConnector
from .models import FetchFailure, SnapshotLockedError, SourceArtifact, SourceSpec, content_sha256

LOCK_SCHEMA_VERSION = 1
DEFAULT_USER_AGENT = "EnterpriseKnowledgeAssistant/1.0 (portfolio research; bounded source sync)"
APPROVED_DISCOVERY_PAGES = {
    "https://nodis3.gsfc.nasa.gov/rpt_current_directives.cfm",
    "https://nodis3.gsfc.nasa.gov/npr_sort.cfm",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def load_manifest(path: Path) -> dict:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValueError(f"Invalid source manifest YAML: {exc}") from exc
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise ValueError("NASA manifest must be an object with schema_version: 1")
    if not data.get("snapshot_id") or not isinstance(data.get("documents"), list):
        raise ValueError("NASA manifest requires snapshot_id and a documents list")
    discovery_pages = set(data.get("discovery_pages") or [])
    if discovery_pages and discovery_pages != APPROVED_DISCOVERY_PAGES:
        raise ValueError("NASA manifest discovery_pages must be the two approved NODIS indexes")
    specs = [SourceSpec.from_dict(item) for item in data["documents"]]
    source_ids = [item.source_id for item in specs]
    filenames = [item.local_source_filename.lower() for item in specs]
    if len(source_ids) != len(set(source_ids)):
        raise ValueError("NASA manifest source_id values must be unique")
    if len(filenames) != len(set(filenames)):
        raise ValueError("NASA manifest local filenames must be unique")
    for spec in specs:
        parsed = urlparse(spec.content_url)
        host = (parsed.hostname or "").lower()
        if parsed.scheme != "https" or host != "nodis3.gsfc.nasa.gov":
            raise ValueError(f"NASA content_url must use the approved NODIS host: {spec.source_id}")
        landing_host = (urlparse(spec.source_url).hostname or "").lower()
        if landing_host != "nodis3.gsfc.nasa.gov":
            raise ValueError(f"NASA source_url must use the approved NODIS host: {spec.source_id}")
        if Path(spec.local_source_filename).name != spec.local_source_filename:
            raise ValueError(f"NASA local filename must not contain directories: {spec.source_id}")
        suffix = Path(spec.local_source_filename).suffix.lower()
        if suffix not in {".html", ".htm", ".pdf"}:
            raise ValueError(f"Unsupported NASA source filename: {spec.local_source_filename}")
        if suffix == ".pdf" and spec.content_type != "application/pdf":
            raise ValueError(f"PDF source has inconsistent content_type: {spec.source_id}")
        if suffix in {".html", ".htm"} and spec.content_type != "text/html":
            raise ValueError(f"HTML source has inconsistent content_type: {spec.source_id}")
    _validate_relationships(specs)
    return {**data, "_specs": specs}


def _validate_relationships(specs: list[SourceSpec]) -> None:
    by_id = {spec.source_id: spec for spec in specs}
    graph = {spec.source_id: [] for spec in specs}
    for spec in specs:
        if spec.supersedes == spec.source_id or spec.superseded_by == spec.source_id:
            raise ValueError(f"Source cannot supersede itself: {spec.source_id}")
        if spec.supersedes in by_id:
            graph[spec.source_id].append(spec.supersedes)
            reverse = by_id[spec.supersedes].superseded_by
            if reverse and reverse != spec.source_id:
                raise ValueError(f"Inconsistent supersession metadata: {spec.source_id}")
        if spec.superseded_by in by_id:
            graph[spec.source_id].append(spec.superseded_by)

    def visit(node: str, stack: set[str], done: set[str]) -> None:
        if node in stack:
            raise ValueError(f"Supersession cycle includes {node}")
        if node in done:
            return
        stack.add(node)
        for child in graph[node]:
            # A declared current/historical pair naturally points both ways;
            # evaluate only the newer -> older supersedes direction for cycles.
            if by_id[node].supersedes == child:
                visit(child, stack, done)
        stack.remove(node)
        done.add(node)

    done: set[str] = set()
    for source_id in graph:
        visit(source_id, set(), done)


class NASAConnector(DocumentConnector):
    def __init__(self, manifest_path: Path, opener: Callable | None = None,
                 clock: Callable[[], str] = utc_now):
        self.manifest_path = manifest_path
        self.manifest = load_manifest(manifest_path)
        self._opener = opener or urlopen
        self._clock = clock

    @property
    def snapshot_id(self) -> str:
        return str(self.manifest["snapshot_id"])

    def discover(self) -> tuple[SourceSpec, ...]:
        return tuple(self.manifest["_specs"])

    def fetch(self, spec: SourceSpec) -> SourceArtifact:
        request = Request(spec.content_url, headers={"User-Agent": DEFAULT_USER_AGENT})
        response = self._opener(request, timeout=60)
        try:
            content = response.read()
        finally:
            close = getattr(response, "close", None)
            if close:
                close()
        self._validate_content(spec, content)
        return SourceArtifact.from_content(spec, content, self._clock())

    @staticmethod
    def _validate_content(spec: SourceSpec, content: bytes) -> None:
        if not content:
            raise ValueError("empty response")
        suffix = Path(spec.local_source_filename).suffix.lower()
        if suffix == ".pdf" and not content.startswith(b"%PDF-"):
            raise ValueError("response is not a PDF")
        if suffix in {".html", ".htm"}:
            prefix = content[:4096].lower()
            if b"<html" not in prefix and b"<!doctype html" not in prefix:
                raise ValueError("response is not HTML")

    def sync(self, raw_dir: Path, lock_path: Path) -> dict:
        """Fetch and atomically lock a snapshot; never mutate an existing lock."""
        raw_dir.mkdir(parents=True, exist_ok=True)
        existing_lock = None
        if lock_path.exists():
            existing_lock = json.loads(lock_path.read_text(encoding="utf-8"))
            if existing_lock.get("snapshot_id") != self.snapshot_id:
                raise SnapshotLockedError(
                    f"{lock_path} already locks snapshot {existing_lock.get('snapshot_id')}"
                )

        documents = []
        failures = []
        existing_by_id = {
            item["source_id"]: item for item in (existing_lock or {}).get("documents", [])
        }
        for spec in self.discover():
            target = raw_dir / spec.local_source_filename
            previous = existing_by_id.get(spec.source_id)
            try:
                if previous:
                    if target.is_file():
                        local_hash = content_sha256(target.read_bytes())
                        if local_hash != previous.get("content_hash"):
                            raise SnapshotLockedError(
                                f"Locked source bytes changed on disk: {spec.local_source_filename}"
                            )
                        documents.append(previous)
                        continue

                    artifact = self.fetch(spec)
                    if artifact.content_hash != previous.get("content_hash"):
                        raise SnapshotLockedError(
                            f"Fetched source hash does not match lock: {spec.local_source_filename}"
                        )
                    if len(artifact.content) != previous.get("byte_size"):
                        raise SnapshotLockedError(
                            f"Fetched source byte size does not match lock: "
                            f"{spec.local_source_filename}"
                        )
                    _atomic_write_bytes(target, artifact.content)
                    documents.append(previous)
                    continue

                artifact = self.fetch(spec)
                if target.exists():
                    current_hash = content_sha256(target.read_bytes())
                    if current_hash != artifact.content_hash:
                        raise SnapshotLockedError(
                            f"Refusing to overwrite existing source: {spec.local_source_filename}"
                        )
                else:
                    _atomic_write_bytes(target, artifact.content)
                documents.append({
                    **spec.to_dict(),
                    "retrieved_at": artifact.retrieved_at,
                    "content_hash": artifact.content_hash,
                    "byte_size": len(artifact.content),
                    "parser_version": str(self.manifest.get("parser_version", "")),
                    "ingestion_config_version": str(
                        self.manifest.get("ingestion_config_version", "")
                    ),
                })
            except SnapshotLockedError:
                raise
            except Exception as exc:
                failures.append(FetchFailure(
                    source_id=spec.source_id,
                    failure_type="retrieval_failure",
                    message=f"{type(exc).__name__}: {exc}",
                    occurred_at=self._clock(),
                    retryable=True,
                ).to_dict())

        locked_at = (existing_lock or {}).get("locked_at") or self._clock()
        lock = {
            "schema_version": LOCK_SCHEMA_VERSION,
            "snapshot_id": self.snapshot_id,
            "locked_at": locked_at,
            "manifest": _portable_manifest_path(self.manifest_path),
            "manifest_hash": content_sha256(self.manifest_path.read_bytes()),
            "expected_document_count": len(self.discover()),
            "document_count": len(documents),
            "failure_count": len(failures),
            "documents": documents,
            "failures": failures,
            "attribution": self.manifest.get("attribution", ""),
            "disclaimer": self.manifest.get("disclaimer", ""),
        }
        if existing_lock is not None:
            if lock != existing_lock:
                raise SnapshotLockedError("Existing NASA snapshot lock is immutable")
            return existing_lock
        _atomic_write_text(lock_path, json.dumps(lock, indent=2) + "\n")
        return lock


def _atomic_write_bytes(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def _atomic_write_text(path: Path, text: str) -> None:
    _atomic_write_bytes(path, text.encode("utf-8"))


def _portable_manifest_path(path: Path) -> str:
    if path.parent.name.lower() == "sources":
        return (Path("sources") / path.name).as_posix()
    return path.name
