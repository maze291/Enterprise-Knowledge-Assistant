"""Create a deterministic archive of the validated NASA source snapshot.

The archive is intended for an immutable release asset or object store, not
normal Git history. It contains the reviewed manifest, immutable lock, exact
source bytes, and a machine-readable archive manifest.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eka.config import NASA_LOCK, NASA_MANIFEST, NASA_RAW_DIR, ROOT
from eka.connectors.models import content_sha256
from eka.connectors.nasa import load_manifest

ARCHIVE_SCHEMA_VERSION = 1
_ZIP_TIMESTAMP = (1980, 1, 1, 0, 0, 0)


def _zip_info(name: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name, date_time=_ZIP_TIMESTAMP)
    info.compress_type = zipfile.ZIP_STORED
    info.create_system = 3
    info.external_attr = 0o100644 << 16
    return info


def build_snapshot_archive(manifest_path: Path, lock_path: Path, raw_dir: Path,
                           output_path: Path) -> dict:
    """Validate and package one snapshot; return safe archive metadata."""
    manifest = load_manifest(manifest_path)
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    manifest_hash = content_sha256(manifest_path.read_bytes())
    if lock.get("snapshot_id") != manifest.get("snapshot_id"):
        raise ValueError("Snapshot ID differs between manifest and lock")
    if lock.get("manifest_hash") != manifest_hash:
        raise ValueError("Manifest hash differs from the immutable lock")
    if lock.get("failure_count"):
        raise ValueError("Cannot archive a source lock containing failures")
    documents = lock.get("documents") or []
    if len(documents) != lock.get("expected_document_count"):
        raise ValueError("Locked document count is incomplete")

    entries: list[tuple[str, bytes]] = [
        ("sources/nasa.yaml", manifest_path.read_bytes()),
        ("sources/nasa.lock.json", lock_path.read_bytes()),
    ]
    archived_documents = []
    for record in sorted(documents, key=lambda item: item["local_source_filename"]):
        filename = record["local_source_filename"]
        source_path = raw_dir / filename
        if not source_path.is_file():
            raise FileNotFoundError(f"Locked source is missing: {filename}")
        content = source_path.read_bytes()
        actual_hash = content_sha256(content)
        if actual_hash != record.get("content_hash"):
            raise ValueError(f"Locked source hash mismatch: {filename}")
        archive_path = f"corpus/nasa/raw/{filename}"
        entries.append((archive_path, content))
        archived_documents.append({
            "source_id": record["source_id"],
            "archive_path": archive_path,
            "content_hash": actual_hash,
            "byte_size": len(content),
        })

    archive_manifest = {
        "schema_version": ARCHIVE_SCHEMA_VERSION,
        "snapshot_id": lock["snapshot_id"],
        "manifest_hash": manifest_hash,
        "document_count": len(archived_documents),
        "documents": archived_documents,
        "restore_verification_command": (
            "python scripts/sync_sources.py --manifest sources/nasa.yaml "
            "--lock sources/nasa.lock.json --raw-dir corpus/nasa/raw"
        ),
    }
    entries.append((
        "SNAPSHOT-ARCHIVE.json",
        (json.dumps(archive_manifest, indent=2) + "\n").encode("utf-8"),
    ))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{output_path.name}.", suffix=".tmp", dir=output_path.parent
    )
    os.close(fd)
    try:
        with zipfile.ZipFile(temporary_name, "w") as archive:
            for name, content in entries:
                archive.writestr(_zip_info(name), content)
        os.replace(temporary_name, output_path)
    finally:
        if os.path.exists(temporary_name):
            os.unlink(temporary_name)

    archive_bytes = output_path.read_bytes()
    return {
        "path": str(output_path),
        "snapshot_id": lock["snapshot_id"],
        "sha256": content_sha256(archive_bytes),
        "byte_size": len(archive_bytes),
        "entry_count": len(entries),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, default=NASA_MANIFEST)
    parser.add_argument("--lock", type=Path, default=NASA_LOCK)
    parser.add_argument("--raw-dir", type=Path, default=NASA_RAW_DIR)
    parser.add_argument(
        "--output", type=Path,
        default=ROOT / "outputs" / "source-snapshots" /
        "nasa-nodis-procedural-2026-07-13.zip",
    )
    args = parser.parse_args()
    result = build_snapshot_archive(
        args.manifest.resolve(), args.lock.resolve(), args.raw_dir.resolve(),
        args.output.resolve(),
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
