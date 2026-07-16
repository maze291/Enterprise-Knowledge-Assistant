# Evaluation comparison: baseline vs improved

Generated 2026-07-12 17:26:00 · generator: extractive · embedder: lsa-local

| Metric | baseline | improved |
| --- | --- | --- |
| Target doc/section Recall@5 | 0.91 | 0.97 |
| MRR | 0.94 | 1.00 |
| nDCG@5 | 0.91 | 0.97 |
| Full-evidence rate | 0.88 | 1.00 |
| Deterministic correctness (0–2) | 1.45 | 2.00 |
| Perfect answers (2/2) | 70% | 100% |
| Over-refusals (answerable) | 0 | 0 |
| Allowed-document citation precision | 0.97 | 0.89 |
| Citation completeness | 1.00 | 1.00 |
| Citation location accuracy | 0.76 | 0.81 |
| Unsupported-answer rate | 100% | 0% |
| Correct abstentions | 0/4 | 4/4 |
| Median latency (ms) | 1.6 | 6.6 |
| p95 latency (ms) | 2.2 | 8.4 |

Access-control checks (improved): 2/2 passed, 0 evidence leaks.

## Per-category correctness (share of max score)

| Category | baseline | improved |
| --- | --- | --- |
| ambiguous | 1.00 | 1.00 |
| direct | 0.86 | 1.00 |
| exact | 1.00 | 1.00 |
| multi | 0.90 | 1.00 |
| unanswerable | 0.00 | 1.00 |
