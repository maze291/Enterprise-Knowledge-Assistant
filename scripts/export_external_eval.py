"""Export a completed NASA result as provider-neutral JSONL for review."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eka.config import RESULTS_DIR
from eka.eval.external import export_review_jsonl


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", type=Path,
                        default=RESULTS_DIR / "nasa_holdout_improved.json")
    parser.add_argument("--out", type=Path,
                        default=Path("runs") / "nasa_external_review.jsonl")
    args = parser.parse_args()
    result = json.loads(args.results.read_text(encoding="utf-8"))
    print(f"exported={export_review_jsonl(result, args.out)} path={args.out}")


if __name__ == "__main__":
    main()
