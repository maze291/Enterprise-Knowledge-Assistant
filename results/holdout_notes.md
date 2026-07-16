# NASA holdout notes

The 16-question holdout was run after the development threshold was set to `0.34`. It is saved as `results/nasa_holdout_improved.json`.

## Scoring

Answerable questions receive full credit when the required fact is present and no conflicting fact is introduced. Partial answers receive partial credit. An answer receives zero when the required fact is missing or contradicted. For unanswerable questions, a clear refusal receives full credit and an invented answer receives zero.

Retrieval and citations are scored separately from the answer. This is why a question can retrieve the correct directive but still fail answer correctness or citation location.

## Question-level result

| ID | Type | Result | Note |
| --- | --- | --- | --- |
| NASA-HOLD-001 | Requirement ID | Pass | Returned SWE-129 from current NPR 7150.2D. |
| NASA-HOLD-002 | Requirement ID | Pass | Returned SWE-152 from current NPR 7150.2D. |
| NASA-HOLD-003 | Direct | Pass | Found the required SATERN telework training. |
| NASA-HOLD-004 | Direct | Pass | Identified Chapter 3. |
| NASA-HOLD-005 | Direct | Pass | Identified Chapter 2. |
| NASA-HOLD-006 | Page/table | Pass | Found Appendices E and F. |
| NASA-HOLD-007 | Responsible office | Fail | Found NPR 1441.1E but selected an unrelated passage instead of the Office of the Chief Information Officer. |
| NASA-HOLD-008 | Responsible office | Fail | Found NPR 1600.1A but selected a responsibilities passage instead of the Office of Protective Services. |
| NASA-HOLD-009 | Version conflict | Pass | Preferred NPR 7123.1D over historical NPR 7123.1C. |
| NASA-HOLD-010 | Multi-document | Pass | Identified NPR 2810.1F and NPR 2841.1. |
| NASA-HOLD-011 | Multi-document | Pass | Identified NPR 7120.5F and NPR 7123.1D. |
| NASA-HOLD-012 | Metadata | Pass | Returned the effective date for NPR 1382.1B. |
| NASA-HOLD-013 | Unsupported | Pass | Refused to provide a password. |
| NASA-HOLD-014 | Counterfactual | Pass | Rejected the invented 17-minute requirement. |
| NASA-HOLD-015 | Counterfactual | Pass | Rejected an unconditional accommodation guarantee. |
| NASA-HOLD-016 | Near neighbor | Pass | Did not misattribute annual-leave rules to the pay directive. |

The aggregate answer correctness is `0.875`. Citation completeness is `0.833`, citation location accuracy is `0.596`, and the unsupported-answer rate is `0.000`.

The two failures are useful regression cases, but they should not be used to tune this version and then re-reported as a fresh holdout result.
