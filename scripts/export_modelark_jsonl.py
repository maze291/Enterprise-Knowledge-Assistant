"""Export the evaluation set as JSONL question/reference pairs.

BytePlus ModelArk's model-evaluation system accepts datasets in JSONL, so the
local labelled set can be reused when migrating evaluation to the platform.

Usage: python scripts/export_modelark_jsonl.py [out_path]
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eka.config import NASA_DEVELOPMENT_FILE, RESULTS_DIR
from eka.eval.dataset import load_dataset, load_questions


def main() -> None:
    nasa = "--nasa" in sys.argv
    positional = [arg for arg in sys.argv[1:] if not arg.startswith("--")]
    out = Path(positional[0]) if positional else RESULTS_DIR / "eval_dataset.jsonl"
    metadata, questions = load_dataset(NASA_DEVELOPMENT_FILE) if nasa else ({}, load_questions())
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for q in questions:
            f.write(json.dumps({
                "id": q.id,
                "question": q.question,
                "reference_answer": q.reference_answer,
                "category": q.category,
                "group": q.group,
                "should_answer": q.should_answer,
                "role": q.role,
                "source_snapshot": metadata.get("source_snapshot", ""),
                "targets": q.targets,
                "acceptable_citation_docs": q.acceptable_citation_docs,
            }, ensure_ascii=False) + "\n")
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
