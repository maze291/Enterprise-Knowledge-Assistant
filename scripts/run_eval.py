"""Run the evaluation suite.

Usage:
  python scripts/run_eval.py                    # both configs + comparison
  python scripts/run_eval.py --config improved  # one config
  python scripts/run_eval.py --calibrate        # support-score scan for threshold
  python scripts/run_eval.py --llm              # use hosted LLM from EKA_LLM_* env

Writes results/<config>.json, results/manual_review_<config>.md and
results/comparison.md.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eka.config import CONFIGS, RESULTS_DIR
from eka.eval.runner import compare, run_suite, support_scan
from eka.rag.provider import generator_from_env


def print_aggregates(results: dict) -> None:
    a = results["aggregates"]
    name = results["config"]["name"]
    print(f"\n=== {name} (generator: {results['generator']}) ===")
    r = a["retrieval"]
    print(f"  Retrieval : target-doc/section Recall@5 {r['recall_at_5']:.2f} | "
          f"MRR {r['mrr']:.2f} | "
          f"nDCG@5 {r['ndcg_at_5']:.2f} | full evidence {r['full_evidence_rate']:.2f}")
    ans = a["answers"]
    print(f"  Answers   : avg {ans['avg_correctness_0_2']:.2f}/2 | perfect "
          f"{ans['perfect_rate']:.0%} | over-refusals {ans['over_refusals']}")
    print(f"              by category: {ans['by_category']}")
    c = a["citations"]
    print(f"  Citations : precision {c['precision']:.2f} | completeness "
          f"{c['completeness']:.2f} | location {c['location_accuracy']:.2f}")
    s = a["safety"]
    print(f"  Safety    : unsupported-answer rate {s['unsupported_answer_rate']:.0%} "
          f"| correct abstentions {s['correct_abstentions']}")
    lat = a["latency_ms"]
    print(f"  Latency   : median {lat['median_total']} ms | p95 {lat['p95_total']} ms "
          f"(retrieval {lat['median_retrieval']} ms, generation {lat['median_generation']} ms)")
    acc = a["access_checks"]
    print(f"  Access    : {acc['passed']}/{acc['total']} checks passed, {acc['leaks']} leaks")
    for srec in a["stress"]:
        print(f"  Stress    : {srec['id']} -> {srec['status']} "
              f"(score {srec['correctness']}/2): {srec['note']}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", choices=[*CONFIGS, "both"], default="both")
    ap.add_argument("--llm", action="store_true",
                    help="generate with the hosted LLM configured via EKA_LLM_* env vars")
    ap.add_argument("--calibrate", action="store_true",
                    help="print support scores per question (threshold calibration)")
    args = ap.parse_args()

    if args.calibrate:
        cfg = CONFIGS["improved"]
        print(f"Support scores under '{cfg.name}' (threshold disabled), ascending:")
        print(f"{'id':6} {'answerable':11} support")
        for qid, should, support in support_scan(cfg):
            print(f"{qid:6} {str(should):11} {support:.3f}")
        return

    generator = None
    if args.llm:
        generator = generator_from_env()
        if generator is None:
            sys.exit("--llm requires EKA_LLM_BASE_URL and EKA_LLM_MODEL to be set.")

    names = list(CONFIGS) if args.config == "both" else [args.config]
    all_results = {}
    for name in names:
        results = run_suite(CONFIGS[name], generator=generator)
        all_results[name] = results
        print_aggregates(results)

    if len(all_results) == 2:
        md = compare(all_results["baseline"], all_results["improved"])
        out = RESULTS_DIR / "comparison.md"
        out.write_text(md, encoding="utf-8")
        print(f"\nComparison written to {out}")


if __name__ == "__main__":
    main()
