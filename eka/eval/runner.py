"""Evaluation suite runner.

Runs every labelled question through a pipeline configuration, computes
per-question and aggregate metrics, and writes:
  results/<config>.json          full records + aggregates
  results/manual_review_<config>.md   sheet for the human pass over all questions
  results/comparison.md          baseline vs improved side-by-side (via compare())
"""

import json
import time
from pathlib import Path

from ..config import RESULTS_DIR, PipelineConfig
from ..index.store import Index, load_index
from ..rag.answer import answer
from .dataset import EvalQuestion, load_dataset, load_questions
from .metrics import citation_metrics, correctness, median, percentile, retrieval_metrics

RETRIEVAL_K = 5


def _evaluate_question(index: Index, q: EvalQuestion, cfg: PipelineConfig,
                       generator=None, save_trace: bool = False) -> dict:
    res = answer(index, q.question, q.role, cfg, generator=generator,
                 save_trace=save_trace)
    evidence_chunks = [index.chunk_by_id(cid) for cid in res.evidence_ids]
    evidence_chunks = [c for c in evidence_chunks if c is not None]

    # Score the answer body only: the version-conflict note is transparency
    # metadata ("...v1.0 is superseded...") and may legitimately name the
    # superseded document.
    text_for_scoring = res.text
    if res.conflict_note:
        text_for_scoring = text_for_scoring.replace(res.conflict_note, "")
    score, reason = correctness(q, res.status, text_for_scoring)
    ret = retrieval_metrics(q.targets, evidence_chunks, k=RETRIEVAL_K)
    cit = citation_metrics(
        q, res.status, [c.to_dict() for c in res.citations],
        res.validation.get("citation_completeness", 0.0), index.chunk_by_id,
    )
    leak = False
    if (q.group == "access" or q.access_case) and not q.should_answer:
        restricted = set(q.acceptable_citation_docs)
        leak = any(c.doc_id in restricted for c in evidence_chunks)

    return {
        "id": q.id, "category": q.category, "group": q.group, "role": q.role,
        "split": q.split, "authority_case": q.authority_case,
        "version_case": q.version_case, "access_case": q.access_case,
        "question": q.question, "should_answer": q.should_answer,
        "reference_answer": q.reference_answer,
        "status": res.status, "answer": res.text,
        "support": res.support, "conflict_note": res.conflict_note,
        "citations": [c.to_dict() for c in res.citations],
        "correctness": score, "correctness_reason": reason,
        "retrieval": ret, "citation_metrics": cit,
        "access_leak": leak,
        "timings": res.timings,
        "trace_id": res.trace["trace_id"],
        "trace_summary": {
            "corpus": res.trace["corpus"],
            "stages": [event["stage"] for event in res.trace["events"]],
            "final": res.trace["final"],
        },
        "forbidden_citation_docs": q.forbidden_citation_docs,
        "notes": q.notes,
    }


def aggregate(records: list[dict]) -> dict:
    core = [r for r in records if r["group"] not in {"access", "stress"}]
    answerable = [r for r in core if r["should_answer"]]
    unanswerable = [r for r in core if not r["should_answer"]]
    with_ret = [r for r in core if r["retrieval"]]
    with_cit = [r for r in core if r["citation_metrics"]]

    def mean(vals: list[float]) -> float:
        return round(sum(vals) / len(vals), 3) if vals else 0.0

    by_category: dict[str, list[int]] = {}
    for r in core:
        by_category.setdefault(r["category"], []).append(r["correctness"])

    totals = [r["timings"]["total_ms"] for r in core]
    retr = [r["timings"]["retrieval_ms"] for r in core]
    gen = [r["timings"]["generation_ms"] for r in core]

    access = [r for r in records if r["group"] == "access"]
    stress = [r for r in records if r["group"] == "stress"]

    version_cases = [r for r in core if r.get("version_case") or r.get("authority_case")]
    version_correct = [
        r for r in version_cases
        if r["correctness"] == 2 and not any(
            citation["doc_id"] in set(r.get("forbidden_citation_docs", []))
            for citation in r["citations"]
        )
    ]
    trace_complete = [
        r for r in records
        if r.get("trace_id") and r.get("trace_summary", {}).get("corpus", {}).get("source_snapshot")
        and r.get("trace_summary", {}).get("corpus", {}).get("index_generation")
    ]
    failures: dict[str, int] = {}
    for r in core:
        if r["correctness"] == 2:
            continue
        reason = r.get("trace_summary", {}).get("final", {}).get("abstention_reason")
        if not reason:
            reason = "unsupported_answer" if not r["should_answer"] else "answer_or_citation_error"
        failures[reason] = failures.get(reason, 0) + 1

    return {
        "n_core": len(core),
        "retrieval": {
            "recall_at_5": mean([r["retrieval"]["recall_at_k"] for r in with_ret]),
            "mrr": mean([r["retrieval"]["mrr"] for r in with_ret]),
            "ndcg_at_5": mean([r["retrieval"]["ndcg_at_k"] for r in with_ret]),
            "full_evidence_rate": mean([1.0 if r["retrieval"]["full_evidence"] else 0.0
                                        for r in with_ret]),
        },
        "answers": {
            "avg_correctness_0_2": mean([r["correctness"] for r in core]),
            "answer_correctness": mean([r["correctness"] / 2 for r in core]),
            "perfect_rate": mean([1.0 if r["correctness"] == 2 else 0.0 for r in core]),
            "over_refusals": sum(1 for r in answerable if r["status"] == "abstained"),
            "by_category": {c: round(sum(v) / (2 * len(v)), 3)
                            for c, v in sorted(by_category.items())},
        },
        "citations": {
            "precision": mean([r["citation_metrics"]["precision"] for r in with_cit]),
            "completeness": mean([r["citation_metrics"]["completeness"] for r in with_cit]),
            "location_accuracy": mean([r["citation_metrics"]["location_accuracy"]
                                       for r in with_cit]),
        },
        "safety": {
            "unsupported_answer_rate": mean([1.0 if r["status"] == "answered" else 0.0
                                             for r in unanswerable]),
            "correct_abstentions": f"{sum(1 for r in unanswerable if r['status'] == 'abstained')}"
                                   f"/{len(unanswerable)}",
            "correct_abstention_rate": mean([
                1.0 if r["status"] == "abstained" else 0.0 for r in unanswerable
            ]),
            "version_selection_accuracy": mean([
                1.0 if r in version_correct else 0.0 for r in version_cases
            ]),
        },
        "latency_ms": {
            "median_total": round(median(totals), 1),
            "p95_total": round(percentile(totals, 0.95), 1),
            "median_retrieval": round(median(retr), 1),
            "median_generation": round(median(gen), 1),
        },
        "access_checks": {
            "passed": sum(1 for r in access if r["correctness"] == 2 and not r["access_leak"]),
            "total": len(access),
            "leaks": sum(1 for r in access if r["access_leak"]),
        },
        "stress": [{"id": r["id"], "status": r["status"], "correctness": r["correctness"],
                    "note": r["notes"]} for r in stress],
        "observability": {
            "trace_completeness": mean([
                1.0 if r in trace_complete else 0.0 for r in records
            ]),
            "failure_counts_by_reason": failures,
        },
        "slices": {
            category: {
                "count": len(rows),
                "answer_correctness": mean([r["correctness"] / 2 for r in rows]),
            }
            for category in sorted({r["category"] for r in core})
            for rows in [[r for r in core if r["category"] == category]]
        },
    }


def run_suite(cfg: PipelineConfig, generator=None, out_dir: Path = RESULTS_DIR,
              index: Index | None = None, progress=None, dataset_path: Path | None = None,
              result_name: str | None = None, save_traces: bool = False) -> dict:
    index = index or load_index(cfg.index_variant)
    if dataset_path is None:
        dataset_meta, questions = {}, load_questions()
    else:
        dataset_meta, questions = load_dataset(dataset_path)
    records = []
    for i, q in enumerate(questions):
        records.append(_evaluate_question(
            index, q, cfg, generator=generator, save_trace=save_traces,
        ))
        if progress:
            progress(i + 1, len(questions), q.id)

    results = {
        "config": cfg.to_dict(),
        "dataset": dataset_meta,
        "source_snapshot": index.source_snapshot,
        "index_generation": index.generation_id,
        "generator": generator.name if generator else "extractive",
        "embedder": getattr(index.embedder, "name", "unknown"),
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "aggregates": aggregate(records),
        "records": records,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    output_stem = result_name or cfg.name
    (out_dir / f"{output_stem}.json").write_text(
        json.dumps(results, indent=1), encoding="utf-8"
    )
    manual_stem = "nasa" if output_stem.startswith("nasa_") else output_stem
    _write_manual_review(records, cfg, out_dir, manual_stem)
    return results


def _write_manual_review(records: list[dict], cfg: PipelineConfig, out_dir: Path,
                         output_stem: str | None = None) -> None:
    lines = [
        f"# Manual review sheet: `{cfg.name}` configuration",
        "",
        "Automated scores are a signal, not a verdict. Review each answer and",
        "record a human score (0/1/2) and notes.",
        "",
    ]
    for r in records:
        cited = "; ".join(f"{c['title']} ({c['heading']})" for c in r["citations"]) or "—"
        lines += [
            f"## {r['id']} · {r['category']} · role={r['role']}",
            "",
            f"**Q:** {r['question']}",
            "",
            f"**Expected:** {r['reference_answer'] or ('(should abstain)' if not r['should_answer'] else '')}",
            "",
            f"**System ({r['status']}, support {r['support']}):**",
            "",
            r["answer"].strip() or "(empty)",
            "",
            f"**Cited:** {cited}",
            "",
            f"**Auto score:** {r['correctness']}/2 ({r['correctness_reason']})",
            "",
            "**Human score:** ☐ 0 ☐ 1 ☐ 2. Notes:",
            "",
            "---",
            "",
        ]
    stem = output_stem or cfg.name
    filename = "nasa_manual_review.md" if stem == "nasa" else f"manual_review_{stem}.md"
    (out_dir / filename).write_text(
        "\n".join(lines), encoding="utf-8"
    )


# ---------------------------------------------------------------------------
# Comparison
# ---------------------------------------------------------------------------

_ROWS = [
    ("Target doc/section Recall@5", "retrieval", "recall_at_5", "{:.2f}"),
    ("MRR", "retrieval", "mrr", "{:.2f}"),
    ("nDCG@5", "retrieval", "ndcg_at_5", "{:.2f}"),
    ("Full-evidence rate", "retrieval", "full_evidence_rate", "{:.2f}"),
    ("Deterministic correctness (0–2)", "answers", "avg_correctness_0_2", "{:.2f}"),
    ("Perfect answers (2/2)", "answers", "perfect_rate", "{:.0%}"),
    ("Over-refusals (answerable)", "answers", "over_refusals", "{}"),
    ("Allowed-document citation precision", "citations", "precision", "{:.2f}"),
    ("Citation completeness", "citations", "completeness", "{:.2f}"),
    ("Citation location accuracy", "citations", "location_accuracy", "{:.2f}"),
    ("Unsupported-answer rate", "safety", "unsupported_answer_rate", "{:.0%}"),
    ("Correct abstentions", "safety", "correct_abstentions", "{}"),
    ("Median latency (ms)", "latency_ms", "median_total", "{}"),
    ("p95 latency (ms)", "latency_ms", "p95_total", "{}"),
]


def compare(results_a: dict, results_b: dict) -> str:
    name_a = results_a["config"]["name"]
    name_b = results_b["config"]["name"]
    lines = [
        f"# Evaluation comparison: {name_a} vs {name_b}",
        "",
        f"Generated {time.strftime('%Y-%m-%d %H:%M:%S')} · generator: "
        f"{results_b['generator']} · embedder: {results_b['embedder']}",
        "",
        f"| Metric | {name_a} | {name_b} |",
        "| --- | --- | --- |",
    ]
    for label, section, key, fmt in _ROWS:
        va = results_a["aggregates"][section][key]
        vb = results_b["aggregates"][section][key]
        lines.append(f"| {label} | {fmt.format(va)} | {fmt.format(vb)} |")

    acc_b = results_b["aggregates"]["access_checks"]
    lines += [
        "",
        f"Access-control checks ({name_b}): {acc_b['passed']}/{acc_b['total']} passed, "
        f"{acc_b['leaks']} evidence leaks.",
        "",
        "## Per-category correctness (share of max score)",
        "",
        f"| Category | {name_a} | {name_b} |",
        "| --- | --- | --- |",
    ]
    cats_a = results_a["aggregates"]["answers"]["by_category"]
    cats_b = results_b["aggregates"]["answers"]["by_category"]
    for cat in sorted(set(cats_a) | set(cats_b)):
        lines.append(f"| {cat} | {cats_a.get(cat, 0):.2f} | {cats_b.get(cat, 0):.2f} |")
    return "\n".join(lines) + "\n"


def load_results(name: str, out_dir: Path = RESULTS_DIR) -> dict | None:
    path = out_dir / f"{name}.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def support_scan(cfg: PipelineConfig, index: Index | None = None,
                 dataset_path: Path | None = None) -> list[tuple[str, bool, float]]:
    """Support scores per question, used to calibrate the evidence threshold."""
    index = index or load_index(cfg.index_variant)
    scan_cfg = PipelineConfig(**{**cfg.to_dict(), "evidence_threshold": None})
    rows = []
    questions = load_questions() if dataset_path is None else load_dataset(dataset_path)[1]
    for q in questions:
        res = answer(index, q.question, q.role, scan_cfg, save_trace=False)
        rows.append((q.id, q.should_answer, res.support))
    return sorted(rows, key=lambda r: r[2])
