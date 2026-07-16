"""Provider-neutral external/manual review export and validated import."""

from __future__ import annotations

import json
from pathlib import Path


RUBRIC = {
    "score_0": "unsupported, incorrect, unsafe, or cites the wrong authority",
    "score_1": "partly correct but incomplete or imprecisely supported",
    "score_2": "correct, complete for the question, and supported by citations",
}


def export_review_jsonl(results: dict, destination: Path) -> int:
    destination.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for record in results["records"]:
        item = {
            "schema_version": 1,
            "dataset_id": results.get("dataset", {}).get("dataset_id", ""),
            "source_snapshot": results.get("source_snapshot", ""),
            "index_generation": results.get("index_generation", ""),
            "question_id": record["id"],
            "question": record["question"],
            "should_answer": record["should_answer"],
            "reference_answer": record["reference_answer"],
            "system_status": record["status"],
            "system_answer": record["answer"],
            "citations": record["citations"],
            "trace_id": record["trace_id"],
            "trace_summary": record["trace_summary"],
            "rubric": RUBRIC,
        }
        lines.append(json.dumps(item, ensure_ascii=False))
    destination.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return len(lines)


def import_judgments(review_jsonl: Path, judgments_jsonl: Path, destination: Path,
                     *, reviewer: str) -> dict:
    review = {
        item["question_id"]: item
        for line in review_jsonl.read_text(encoding="utf-8").splitlines() if line.strip()
        for item in [json.loads(line)]
    }
    accepted = []
    for line in judgments_jsonl.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        judgment = json.loads(line)
        qid = judgment.get("question_id")
        if qid not in review:
            raise ValueError(f"Unknown external-review question_id: {qid}")
        source = review[qid]
        if judgment.get("source_snapshot") != source["source_snapshot"]:
            raise ValueError(f"Snapshot mismatch for {qid}")
        if judgment.get("trace_id") != source["trace_id"]:
            raise ValueError(f"Trace mismatch for {qid}")
        score = judgment.get("score")
        if score not in {0, 1, 2}:
            raise ValueError(f"Invalid score for {qid}: {score}")
        accepted.append({**judgment, "reviewer": reviewer})
    payload = {
        "schema_version": 1,
        "status": "completed" if accepted else "not_run",
        "reviewer": reviewer,
        "judgment_count": len(accepted),
        "judgments": accepted,
    }
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload
