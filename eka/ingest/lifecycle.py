"""Synchronous, file-backed document synchronization lifecycle."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

LIFECYCLE_SCHEMA_VERSION = 1
DISPOSITIONS = {"new", "unchanged", "updated", "removed"}
STAGES = {"discovered", "fetched", "parsed", "indexed", "failed", "historical", "missing"}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def source_fingerprint(documents: list[dict]) -> str:
    rows = sorted((item["source_id"], item["content_hash"]) for item in documents)
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode("utf-8")).hexdigest()


@dataclass
class PlannedDocument:
    source_id: str
    stable_document_id: str
    content_hash: str
    source_status: str
    disposition: str
    stage: str
    discovered_at: str
    fetched_at: str = ""
    parsed_at: str = ""
    indexed_at: str = ""
    last_successful_at: str = ""
    failure_type: str = ""
    failure_message: str = ""


class LifecycleManager:
    def __init__(self, state_dir: Path, profile: str,
                 clock: Callable[[], str] = utc_now):
        self.profile = profile
        self.root = state_dir / profile
        self.state_path = self.root / "state.json"
        self.attempts_dir = self.root / "attempts"
        self.clock = clock

    def state(self) -> dict:
        if not self.state_path.exists():
            return {
                "schema_version": LIFECYCLE_SCHEMA_VERSION,
                "profile": self.profile,
                "documents": {},
            }
        return json.loads(self.state_path.read_text(encoding="utf-8"))

    def begin(self, source_lock: dict, force_rebuild: bool = False) -> dict:
        now = self.clock()
        previous = self.state()
        previous_docs = previous.get("documents", {})
        desired = {item["source_id"]: item for item in source_lock.get("documents", [])}
        items: list[PlannedDocument] = []
        for source_id, item in desired.items():
            old = previous_docs.get(source_id)
            if old is None:
                disposition = "new"
            elif old.get("content_hash") != item.get("content_hash"):
                disposition = "updated"
            else:
                disposition = "unchanged"
            source_status = item.get("status", "current")
            stage = "historical" if source_status in {"historical", "obsolete"} else "discovered"
            items.append(PlannedDocument(
                source_id=source_id,
                stable_document_id=item.get("stable_document_id", source_id),
                content_hash=item.get("content_hash", ""),
                source_status=source_status,
                disposition=disposition,
                stage=stage,
                discovered_at=now,
                fetched_at=(old or {}).get("fetched_at", ""),
                parsed_at=(old or {}).get("parsed_at", ""),
                indexed_at=(old or {}).get("indexed_at", ""),
                last_successful_at=(old or {}).get("last_successful_at", ""),
            ))
        for source_id, old in previous_docs.items():
            if source_id not in desired and old.get("source_status") != "missing":
                items.append(PlannedDocument(
                    source_id=source_id,
                    stable_document_id=old.get("stable_document_id", source_id),
                    content_hash=old.get("content_hash", ""),
                    source_status="missing",
                    disposition="removed",
                    stage="missing",
                    discovered_at=now,
                    fetched_at=old.get("fetched_at", ""),
                    parsed_at=old.get("parsed_at", ""),
                    indexed_at=old.get("indexed_at", ""),
                    last_successful_at=old.get("last_successful_at", ""),
                ))

        attempt_id = f"sync-{re.sub(r'[^0-9]', '', now)[:14]}-{uuid.uuid4().hex[:8]}"
        attempt = {
            "schema_version": LIFECYCLE_SCHEMA_VERSION,
            "attempt_id": attempt_id,
            "profile": self.profile,
            "source_snapshot": source_lock.get("snapshot_id", ""),
            "source_fingerprint": source_fingerprint(source_lock.get("documents", [])),
            "force_rebuild": force_rebuild,
            "status": "running",
            "started_at": now,
            "completed_at": "",
            "previous_generation_id": previous.get("active_generation_id", ""),
            "generation_id": "",
            "failure_type": "",
            "failure_message": "",
            "documents": [asdict(item) for item in items],
        }
        _atomic_write_json(self.attempts_dir / f"{attempt_id}.json", attempt)
        return attempt

    def transition(self, attempt_id: str, source_id: str, stage: str,
                   failure_type: str = "", failure_message: str = "") -> dict:
        if stage not in STAGES:
            raise ValueError(f"Unknown lifecycle stage: {stage}")
        attempt = self.attempt(attempt_id)
        item = next((row for row in attempt["documents"] if row["source_id"] == source_id), None)
        if item is None:
            raise KeyError(source_id)
        now = self.clock()
        item["stage"] = stage
        if stage == "fetched":
            item["fetched_at"] = now
        elif stage == "parsed":
            item["parsed_at"] = now
        elif stage == "indexed":
            item["indexed_at"] = now
        elif stage == "failed":
            item["failure_type"] = failure_type or "processing_failure"
            item["failure_message"] = _safe_message(failure_message)
        _atomic_write_json(self.attempts_dir / f"{attempt_id}.json", attempt)
        return attempt

    def finish(self, attempt_id: str, *, success: bool, generation_id: str = "",
               failure_type: str = "", failure_message: str = "") -> dict:
        attempt = self.attempt(attempt_id)
        now = self.clock()
        attempt["status"] = "succeeded" if success else "failed"
        attempt["completed_at"] = now
        attempt["generation_id"] = generation_id
        if not success:
            attempt["failure_type"] = failure_type or "processing_failure"
            attempt["failure_message"] = _safe_message(failure_message)
        _atomic_write_json(self.attempts_dir / f"{attempt_id}.json", attempt)

        if success:
            previous = self.state()
            prior_docs = previous.get("documents", {})
            documents = {}
            for item in attempt["documents"]:
                old = prior_docs.get(item["source_id"], {})
                if item["disposition"] == "removed":
                    documents[item["source_id"]] = {
                        **old,
                        "source_id": item["source_id"],
                        "stable_document_id": item["stable_document_id"],
                        "content_hash": item["content_hash"],
                        "source_status": "missing",
                        "disposition": "removed",
                        "missing_at": now,
                    }
                    continue
                documents[item["source_id"]] = {
                    "source_id": item["source_id"],
                    "stable_document_id": item["stable_document_id"],
                    "content_hash": item["content_hash"],
                    "source_status": item["source_status"],
                    "disposition": item["disposition"],
                    "discovered_at": item["discovered_at"],
                    "fetched_at": item["fetched_at"] or old.get("fetched_at", ""),
                    "parsed_at": item["parsed_at"] or old.get("parsed_at", ""),
                    "indexed_at": item["indexed_at"] or old.get("indexed_at", ""),
                    "last_successful_at": now,
                    "generation_id": generation_id,
                }
            state = {
                "schema_version": LIFECYCLE_SCHEMA_VERSION,
                "profile": self.profile,
                "source_snapshot": attempt["source_snapshot"],
                "source_fingerprint": attempt["source_fingerprint"],
                "active_generation_id": generation_id,
                "last_successful_at": now,
                "last_attempt_id": attempt_id,
                "documents": documents,
            }
            _atomic_write_json(self.state_path, state)
        return attempt

    def attempt(self, attempt_id: str) -> dict:
        return json.loads(
            (self.attempts_dir / f"{attempt_id}.json").read_text(encoding="utf-8")
        )

    def attempts(self) -> list[dict]:
        if not self.attempts_dir.exists():
            return []
        return [json.loads(path.read_text(encoding="utf-8"))
                for path in sorted(self.attempts_dir.glob("*.json"))]


def needs_index(attempt: dict, has_active_generation: bool) -> bool:
    if attempt.get("force_rebuild") or not has_active_generation:
        return True
    return any(item["disposition"] in {"new", "updated", "removed"}
               for item in attempt.get("documents", []))


def _safe_message(value) -> str:
    text = str(value)
    text = re.sub(
        r"(?i)(api[_-]?key|authorization|token|secret)(\s*[:=]\s*)\S+",
        r"\1\2[REDACTED]", text,
    )
    return text[:1000]


def _atomic_write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        # OneDrive/antivirus can briefly hold a destination after it has been
        # read.  Retrying the same atomic replacement keeps the old valid JSON
        # visible throughout and avoids falling back to an unsafe in-place write.
        for attempt in range(7):
            try:
                os.replace(tmp_name, path)
                break
            except PermissionError:
                if attempt == 6:
                    raise
                time.sleep(0.05 * (attempt + 1))
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
