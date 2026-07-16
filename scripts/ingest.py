"""Build both retrieval indexes (fixed-size baseline, heading-aware improved).

Usage:
  python scripts/ingest.py
  python scripts/ingest.py --profile nasa --variant heading
"""

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eka.config import INDEX_DIR, NASA_INDEX_DIR, NASA_LOCK, NASA_RAW_DIR
from eka.index.store import build_index
from eka.ingest.parser import metadata_from_lock


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", choices=("meridian", "nasa"), default="meridian")
    parser.add_argument("--variant", choices=("fixed", "heading", "both"), default="both")
    args = parser.parse_args()

    variants = ("fixed", "heading") if args.variant == "both" else (args.variant,)
    corpus_dir = NASA_RAW_DIR if args.profile == "nasa" else None
    out_root = NASA_INDEX_DIR if args.profile == "nasa" else INDEX_DIR
    metadata = metadata_from_lock(NASA_LOCK) if args.profile == "nasa" else None
    for variant in variants:
        t0 = time.perf_counter()
        kwargs = {"out_root": out_root, "metadata_by_filename": metadata}
        if corpus_dir is not None:
            kwargs["corpus_dir"] = corpus_dir
        index = build_index(variant, **kwargs)
        secs = time.perf_counter() - t0
        print(
            f"[{variant}] {len(index.docs)} docs -> {len(index.chunks)} chunks, "
            f"embedder={index.embedder.name}, dim={index.dense.shape[1]}, "
            f"{secs:.1f}s"
        )


if __name__ == "__main__":
    main()
