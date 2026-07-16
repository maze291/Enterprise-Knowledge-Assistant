"""Synchronize and lock the deliberately bounded NASA source snapshot."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eka.config import ROOT
from eka.connectors.nasa import NASAConnector


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, default=ROOT / "sources" / "nasa.yaml")
    parser.add_argument("--lock", type=Path, default=ROOT / "sources" / "nasa.lock.json")
    parser.add_argument("--raw-dir", type=Path, default=ROOT / "corpus" / "nasa" / "raw")
    args = parser.parse_args()

    connector = NASAConnector(args.manifest)
    lock = connector.sync(args.raw_dir, args.lock)
    print(f"snapshot={lock['snapshot_id']}")
    print(f"documents={lock['document_count']} failures={lock['failure_count']}")
    for failure in lock["failures"]:
        print(f"FAILED {failure['source_id']}: {failure['message']}")
    if lock["failure_count"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
