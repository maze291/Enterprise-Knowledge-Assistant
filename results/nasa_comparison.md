# Evaluation comparison: nasa_development_baseline vs nasa_development_improved

Generated 2026-07-13 16:21:44 · generator: extractive · embedder: lsa-local

| Metric | nasa_development_baseline | nasa_development_improved |
| --- | --- | --- |
| Target doc/section Recall@5 | 0.04 | 0.92 |
| MRR | 0.04 | 0.87 |
| nDCG@5 | 0.04 | 0.86 |
| Full-evidence rate | 0.04 | 0.89 |
| Deterministic correctness (0–2) | 0.35 | 1.79 |
| Perfect answers (2/2) | 18% | 88% |
| Over-refusals (answerable) | 19 | 1 |
| Allowed-document citation precision | 0.00 | 0.88 |
| Citation completeness | 1.00 | 0.88 |
| Citation location accuracy | 0.00 | 0.58 |
| Unsupported-answer rate | 25% | 0% |
| Correct abstentions | 6/8 | 8/8 |
| Median latency (ms) | 10.1 | 39.3 |
| p95 latency (ms) | 12.9 | 60.7 |

Access-control checks (nasa_development_improved): 0/0 passed, 0 evidence leaks.

## Per-category correctness (share of max score)

| Category | nasa_development_baseline | nasa_development_improved |
| --- | --- | --- |
| adversarial_near_neighbor | 0.00 | 1.00 |
| ambiguous | 1.00 | 1.00 |
| authority | 0.00 | 1.00 |
| citation_lure | 0.00 | 1.00 |
| counterfactual | 0.33 | 1.00 |
| direct | 0.00 | 0.86 |
| exact_identifier | 0.00 | 1.00 |
| fact_absent | 1.00 | 1.00 |
| multi_document | 0.00 | 0.88 |
| page_table | 0.00 | 0.50 |
| provenance | 0.00 | 0.75 |
| unsupported | 1.00 | 1.00 |
| version_conflict | 0.00 | 1.00 |
