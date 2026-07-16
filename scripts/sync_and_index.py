"""Build and atomically activate an index from the locked local NASA snapshot."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eka.config import (LIFECYCLE_DIR, NASA_INDEX_DIR, NASA_LOCK, NASA_RAW_DIR,
                        nasa_lifecycle_profile)
from eka.connectors.models import content_sha256
from eka.index.generations import GenerationManager, GenerationValidationError
from eka.index.store import build_index
from eka.ingest.lifecycle import LifecycleManager, needs_index
from eka.ingest.parser import metadata_from_lock, parse_any


def run_sync(force_rebuild: bool = False, variant: str = "heading") -> dict:
    source_lock = json.loads(NASA_LOCK.read_text(encoding="utf-8"))
    # Keep each chunking experiment's lifecycle independent.  The heading
    # profile retains the original ``nasa`` path used by the UI; a fixed-size
    # baseline must never replace its active-generation record.
    lifecycle_profile = nasa_lifecycle_profile(variant)
    lifecycle = LifecycleManager(LIFECYCLE_DIR, lifecycle_profile)
    generations = GenerationManager(NASA_INDEX_DIR, variant)
    attempt = lifecycle.begin(source_lock, force_rebuild=force_rebuild)
    attempt_id = attempt["attempt_id"]
    failure_kind = "indexing_failure"
    by_filename = metadata_from_lock(NASA_LOCK)
    by_id = {item["source_id"]: item for item in source_lock["documents"]}

    if not needs_index(attempt, generations.active_dir() is not None):
        current = generations.current() or {}
        lifecycle.finish(attempt_id, success=True,
                         generation_id=current.get("generation_id", ""))
        return lifecycle.attempt(attempt_id)

    try:
        if source_lock.get("failure_count"):
            failure_kind = "validation_failure"
            raise ValueError("Source lock contains retrieval failures")
        for item in attempt["documents"]:
            if item["disposition"] == "removed":
                continue
            record = by_id[item["source_id"]]
            path = NASA_RAW_DIR / record["local_source_filename"]
            if not path.is_file():
                failure_kind = "retrieval_failure"
                lifecycle.transition(
                    attempt_id, item["source_id"], "failed",
                    "retrieval_failure", f"Locked source is missing: {path.name}",
                )
                raise FileNotFoundError(path)
            actual_hash = content_sha256(path.read_bytes())
            if actual_hash != record["content_hash"]:
                failure_kind = "validation_failure"
                lifecycle.transition(
                    attempt_id, item["source_id"], "failed",
                    "validation_failure", f"Locked source hash mismatch: {path.name}",
                )
                raise ValueError(f"Locked source hash mismatch: {path.name}")
            lifecycle.transition(attempt_id, item["source_id"], "fetched")
            try:
                parse_any(path, by_filename[path.name])
            except Exception as exc:
                failure_kind = "parsing_failure"
                lifecycle.transition(
                    attempt_id, item["source_id"], "failed",
                    "parsing_failure", f"{type(exc).__name__}: {exc}",
                )
                raise
            lifecycle.transition(attempt_id, item["source_id"], "parsed")

        def builder(staging: Path):
            build_index(
                variant, corpus_dir=NASA_RAW_DIR, metadata_by_filename=by_filename,
                out_dir=staging,
            )

        manifest = generations.stage(
            builder,
            source_snapshot=source_lock["snapshot_id"],
            documents=source_lock["documents"],
            config={"variant": variant, "profile": lifecycle_profile},
        )
        generations.activate(manifest["generation_id"])
        for item in attempt["documents"]:
            if item["disposition"] != "removed":
                lifecycle.transition(attempt_id, item["source_id"], "indexed")
        lifecycle.finish(attempt_id, success=True, generation_id=manifest["generation_id"])
    except Exception as exc:
        if isinstance(exc, GenerationValidationError):
            failure_kind = "validation_failure"
        lifecycle.finish(
            attempt_id, success=False, failure_type=failure_kind,
            failure_message=f"{type(exc).__name__}: {exc}",
        )
        raise
    return lifecycle.attempt(attempt_id)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force-rebuild", action="store_true")
    parser.add_argument("--variant", choices=("fixed", "heading"), default="heading")
    args = parser.parse_args()
    attempt = run_sync(force_rebuild=args.force_rebuild, variant=args.variant)
    counts = {}
    for item in attempt["documents"]:
        counts[item["disposition"]] = counts.get(item["disposition"], 0) + 1
    print(f"attempt={attempt['attempt_id']} status={attempt['status']}")
    print(f"generation={attempt['generation_id']} dispositions={counts}")


if __name__ == "__main__":
    main()
