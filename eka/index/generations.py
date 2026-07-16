"""Atomic, validated local index generations.

A generation is built in a staging directory, validated as a complete unit,
then renamed into place. Serving changes only when ``current.json`` is replaced.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import numpy as np

GENERATION_SCHEMA_VERSION = 1
REQUIRED_INDEX_FILES = {"chunks.json", "dense.npy"}


class GenerationValidationError(RuntimeError):
    pass


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def corpus_fingerprint(documents: list[dict]) -> str:
    rows = sorted(
        (item.get("source_id") or item.get("doc_id"), item.get("content_hash", ""))
        for item in documents
    )
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode("utf-8")).hexdigest()


def new_generation_id(clock: Callable[[], str] = utc_now) -> str:
    stamp = re.sub(r"[^0-9]", "", clock())[:14]
    return f"g-{stamp}-{uuid.uuid4().hex[:8]}"


class GenerationManager:
    def __init__(self, index_root: Path, variant: str,
                 clock: Callable[[], str] = utc_now):
        self.index_root = index_root
        self.variant = variant
        self.variant_dir = index_root / variant
        self.generations_dir = self.variant_dir / "generations"
        self.failed_dir = self.variant_dir / "failed"
        self.pointer_path = self.variant_dir / "current.json"
        self.clock = clock

    def current(self) -> dict | None:
        if not self.pointer_path.exists():
            return None
        return json.loads(self.pointer_path.read_text(encoding="utf-8"))

    def active_dir(self) -> Path | None:
        pointer = self.current()
        if not pointer:
            return None
        directory = self.generations_dir / pointer["generation_id"]
        return directory if directory.is_dir() else None

    def stage(self, builder: Callable[[Path], object], *, source_snapshot: str,
              documents: list[dict], config: dict, generation_id: str | None = None) -> dict:
        generation_id = generation_id or new_generation_id(self.clock)
        self.generations_dir.mkdir(parents=True, exist_ok=True)
        staging = self.generations_dir / f".staging-{generation_id}"
        final = self.generations_dir / generation_id
        if staging.exists() or final.exists():
            raise FileExistsError(f"Generation already exists: {generation_id}")
        staging.mkdir()
        phase = "indexing"
        try:
            builder(staging)
            phase = "validation"
            manifest = self.validate(
                staging, generation_id=generation_id, source_snapshot=source_snapshot,
                expected_documents=documents, config=config,
            )
            _atomic_write_json(staging / "generation.json", manifest)
            os.replace(staging, final)
            return manifest
        except Exception as exc:
            self.failed_dir.mkdir(parents=True, exist_ok=True)
            failure_dir = self.failed_dir / generation_id
            failure = {
                "generation_id": generation_id,
                "failed_at": self.clock(),
                "failure_type": (
                    "validation_failure"
                    if phase == "validation" or isinstance(exc, GenerationValidationError)
                    else "indexing_failure"
                ),
                "message": _safe_message(exc),
                "artifacts_path": str(staging),
            }
            _atomic_write_json(staging / "failure.json", failure)
            _atomic_write_json(failure_dir / "failure.json", failure)
            quarantine = self.generations_dir / f".failed-{generation_id}"
            try:
                if not quarantine.exists():
                    os.replace(staging, quarantine)
                    failure["artifacts_path"] = str(quarantine)
                    _atomic_write_json(failure_dir / "failure.json", failure)
            except OSError:
                # Some Windows/OneDrive combinations deny directory renames.
                # Keep the staging directory quarantined by its hidden name;
                # the durable failure record points to its exact location.
                pass
            raise

    def validate(self, directory: Path, *, generation_id: str,
                 source_snapshot: str, expected_documents: list[dict],
                 config: dict) -> dict:
        missing = sorted(name for name in REQUIRED_INDEX_FILES if not (directory / name).is_file())
        if missing:
            raise GenerationValidationError(f"Missing index files: {', '.join(missing)}")
        try:
            payload = json.loads((directory / "chunks.json").read_text(encoding="utf-8"))
            dense = np.load(directory / "dense.npy", allow_pickle=False)
        except Exception as exc:
            raise GenerationValidationError(f"Unreadable index artifact: {_safe_message(exc)}") from exc

        docs = payload.get("docs") or []
        chunks = payload.get("chunks") or []
        doc_ids = [item.get("doc_id") for item in docs]
        chunk_ids = [item.get("id") for item in chunks]
        if not docs or not chunks:
            raise GenerationValidationError("Generation must contain documents and chunks")
        if len(doc_ids) != len(set(doc_ids)) or None in doc_ids:
            raise GenerationValidationError("Document identifiers must be present and unique")
        if len(chunk_ids) != len(set(chunk_ids)) or None in chunk_ids:
            raise GenerationValidationError("Chunk identifiers must be present and unique")
        if any(item.get("doc_id") not in set(doc_ids) for item in chunks):
            raise GenerationValidationError("Chunk references an unknown document")
        if dense.ndim != 2 or dense.shape[0] != len(chunks) or dense.shape[1] < 1:
            raise GenerationValidationError("Dense matrix shape does not match chunk records")
        if not np.isfinite(dense).all():
            raise GenerationValidationError("Dense matrix contains non-finite values")

        expected_ids = {item.get("source_id") or item.get("doc_id") for item in expected_documents}
        if expected_ids and set(doc_ids) != expected_ids:
            missing_ids = sorted(expected_ids - set(doc_ids))
            extra_ids = sorted(set(doc_ids) - expected_ids)
            raise GenerationValidationError(
                f"Generation document set mismatch; missing={missing_ids}, extra={extra_ids}"
            )
        if any(not item.get("content_hash") for item in docs):
            raise GenerationValidationError("Every document must carry a content hash")

        files = {}
        for path in sorted(directory.iterdir(), key=lambda item: item.name):
            if path.is_file():
                files[path.name] = {"sha256": file_sha256(path), "bytes": path.stat().st_size}
        return {
            "schema_version": GENERATION_SCHEMA_VERSION,
            "generation_id": generation_id,
            "variant": self.variant,
            "source_snapshot": source_snapshot,
            "corpus_fingerprint": corpus_fingerprint(expected_documents),
            "created_at": self.clock(),
            "document_count": len(docs),
            "chunk_count": len(chunks),
            "vector_shape": list(dense.shape),
            "embedder": payload.get("embedder", "unknown"),
            "config": config,
            "files": files,
        }

    def activate(self, generation_id: str) -> dict:
        generation_dir = self.generations_dir / generation_id
        manifest_path = generation_dir / "generation.json"
        if not manifest_path.is_file():
            raise GenerationValidationError(f"Generation is not validated: {generation_id}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        pointer = {
            "schema_version": 1,
            "generation_id": generation_id,
            "activated_at": self.clock(),
            "generation_manifest_hash": file_sha256(manifest_path),
            "source_snapshot": manifest["source_snapshot"],
            "corpus_fingerprint": manifest["corpus_fingerprint"],
        }
        self.variant_dir.mkdir(parents=True, exist_ok=True)
        _atomic_write_json(self.pointer_path, pointer)
        return pointer


def _safe_message(exc: Exception) -> str:
    text = f"{type(exc).__name__}: {exc}"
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
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
