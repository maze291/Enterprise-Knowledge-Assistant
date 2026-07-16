"""Validate and import human or hosted external-review judgments."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eka.config import RESULTS_DIR
from eka.eval.external import import_judgments


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("review", type=Path)
    parser.add_argument("judgments", type=Path)
    parser.add_argument("--reviewer", required=True)
    parser.add_argument("--out", type=Path,
                        default=RESULTS_DIR / "nasa_external_review.json")
    args = parser.parse_args()
    result = import_judgments(
        args.review, args.judgments, args.out, reviewer=args.reviewer,
    )
    print(f"status={result['status']} judgments={result['judgment_count']}")


if __name__ == "__main__":
    main()
