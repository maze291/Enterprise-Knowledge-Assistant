# Evaluation notes

## NASA questions

The NASA set contains 34 development questions and 16 holdout questions. The development set includes direct lookups, requirement IDs, current-versus-historical conflicts, multi-document questions, absent facts, citation traps, and ambiguous wording.

The main pipeline uses heading-aware chunks, BM25 and local LSA retrieval, reciprocal-rank fusion, current-version handling, and the offline extractive generator.

The evidence threshold is `0.34`. It was selected from the development set; the lowest supported development answer observed during calibration was about `0.358`. The threshold is recorded in `results/nasa_development_improved.json`.

The numerical threshold is not the only refusal rule. Identifier handling, requested-fact checks, ambiguity checks, version preference, and citation validation can still reject a high-scoring passage that does not answer the question.

| Metric | Baseline | Main pipeline | Holdout |
| --- | ---: | ---: | ---: |
| Target document/section Recall@5 | 0.038 | 0.923 | 1.000 |
| MRR | 0.038 | 0.867 | 0.958 |
| Answer correctness | 0.176 | 0.897 | 0.875 |
| Allowed-document citation precision | 0.000 | 0.879 | 1.000 |
| Citation completeness | 1.000 | 0.880 | 0.833 |
| Citation location accuracy | 0.000 | 0.578 | 0.596 |
| Correct abstention rate | 0.750 | 1.000 | 1.000 |
| Unsupported-answer rate | 0.250 | 0.000 | 0.000 |

The holdout found two extraction errors. For NPR 1441.1E and NPR 1600.1A, retrieval found the correct directive but the answer did not extract the responsible-office metadata. No threshold or retrieval change was made from those cases. The split is now a regression set, not an unseen evaluation.

## Synthetic access-control questions

The Meridian fixture uses a separate threshold of `0.365`. It contains fictional policies and roles designed to test restricted-document filtering, superseded instructions, and missing facts.

Two adversarial questions have strong topical matches even though the requested fact is absent. One asks about a product capability documented only for a different product; another asks for a pay rate in a passage that describes duties but no pay. The requested-fact check rejects both.

NASA and Meridian scores are kept separate because they test different things. NASA provides a real public policy corpus. Meridian provides controlled permission and conflict cases.

## Commands

```powershell
# Development result
python scripts\run_nasa_eval.py --split development --config improved

# Existing holdout regression
python scripts\run_nasa_eval.py --split holdout --config improved --enforce-gates

# Synthetic fixture benchmark
python scripts\run_eval.py
```

These datasets are small and project-specific. They are useful for regression testing and comparing the two retrieval configurations, but they do not estimate production performance.
