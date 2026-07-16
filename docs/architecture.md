# How the system works

The application has four main jobs: keep a known set of source files, turn those files into searchable passages, decide whether the passages support a question, and show how that decision was made.

## Source snapshot

`sources/nasa.yaml` is an allow-list of 18 NODIS documents. The NASA connector does not crawl the site. It checks that every URL uses `nodis3.gsfc.nasa.gov`, that source IDs and filenames are unique, and that the expected number of documents is present.

After a successful download, `sources/nasa.lock.json` records the source metadata and a SHA-256 hash for every file. The hash is a fingerprint of the bytes. If a file changes, the fingerprint changes too.

The snapshot has 15 current directives and three historical predecessors. The older versions are useful because they let the retrieval tests check that a plausible but superseded answer is not preferred over current policy.

## Synchronization and indexing

The synchronizer classifies each source as new, unchanged, updated, removed, historical, or failed. An unchanged source keeps the same stable ID and content hash, so it does not need to be parsed and indexed again.

The parser keeps PDF page numbers and HTML headings. The heading-aware index tries to keep a section together instead of cutting every document at a fixed character count. This is helpful for policy documents because a heading often defines the scope of the paragraphs below it, and the page or section label can be used in a citation.

Two indexes are available:

- `heading` is the main index and uses section-aware chunks;
- `fixed` is a baseline made from fixed-size chunks.

Each rebuild writes a new generation rather than editing the active files in place. The new generation is loaded and checked before a small pointer file is replaced. That pointer update is atomic, which means readers see either the old complete index or the new complete index. If parsing or validation fails, the pointer is left alone and the previous generation remains available.

## Retrieval

BM25 and LSA solve different search problems.

BM25 is strong when the question contains an exact directive number, requirement ID, office name, or unusual policy term. LSA can retrieve a relevant passage when the question and the document use different wording. The application runs both, combines their ranks with reciprocal-rank fusion, and then applies a few narrow adjustments:

- exact directive and requirement identifiers receive a boost;
- historical versions are downranked when a current successor exists;
- documents outside the simulated role are removed before retrieval;
- passages are reranked using question and passage features.

Access filtering happens before candidate passages are scored. That ordering matters for the synthetic Meridian tests because a restricted passage should not appear in evidence, logs, or intermediate rankings for an unauthorized role.

## Answering and refusal

A high retrieval score does not automatically make a question answerable. The support check also looks for the requested subject and fact in the selected passages. This catches cases such as a document that discusses on-call duties but says nothing about an on-call pay rate.

When the evidence passes the support checks, the default generator extracts an answer from the selected passages. Each citation is then checked against the chosen document and location. If support is weak, missing, or ambiguous, the application declines to answer and gives a short reason.

Hosted generation can be enabled through local environment variables, but it uses the same retrieved evidence and citation validation. Saved benchmark numbers use the offline extractive path so they can be reproduced without an API account.

If a configured hosted generator times out or returns an error, the API records a `hosted_generation_fallback` event and reruns the same request with deterministic extractive generation. The returned generation latency includes both the failed hosted attempt and the fallback. This preserves a useful answer path during a provider outage without pretending that hosted generation succeeded.

## FastAPI service boundary

The HTTP service is deliberately one small process around the existing `answer()` function. A FastAPI lifespan hook loads one immutable NASA heading index when the process starts, and every request reads that same in-memory index. The service does not introduce a database, queue, or separate retrieval service.

The documented endpoints are:

- `POST /ask` for an answer or abstention with citations, retrieval and generation latency, the loaded index version, and a request ID;
- `GET /health` for readiness, service version, generation mode, disclaimer, and serving index version;
- `GET /documents` for an explicit safe projection of public document metadata;
- `GET /index-version` for the source snapshot, active generation, index variant, and document/chunk counts;
- `GET /metrics-summary` for bounded process-local operational evidence.

`/documents` does not serialize internal `DocMeta` objects directly, so local paths and unrelated parser fields are not exposed. `/ask` accepts a question of at most 2,000 characters and uses the fixed NASA improved configuration and employee role.

The environment-backed service settings are kept in `eka/api/config.py`. `EKA_INDEX_ROOT` and `EKA_INDEX_VARIANT` select the immutable index; `EKA_HOST`, `EKA_PORT` or managed-host `PORT`, and `EKA_LOG_LEVEL` configure serving; `EKA_SERVICE_VERSION` identifies the build. `EKA_DEPLOYMENT_LABEL` defaults to `Production-oriented portfolio prototype`. A verified managed deployment sets it to **Publicly deployed, production-oriented prototype** only after the public HTTPS endpoint exists and passes the smoke test.

## Traces

Every query produces an ordered trace. It includes:

- the source snapshot and index generation;
- initial BM25 and LSA results;
- access and version filters;
- combined and reranked scores;
- selected evidence;
- the support and answerability decisions;
- citation validation and timing.

The trace labels deterministic pipeline events separately from heuristic hints and generated text. For example, an inferred directive number is recorded as a query hint, not as a verified fact. API keys, authorization headers, tokens, and full environment values are excluded.

## Request correlation, logs, and operational metrics

FastAPI middleware accepts a conservative `X-Request-ID` value or creates a UUID. The same value appears in the response header, the `/ask` body, and JSON log events so one request can be followed without logging its question text.

The service writes one-line JSON events to standard output. Events cover service start/stop, request completion/failure, answer completion, and hosted-generation fallback. Answer events include answer status, citation count, support score, stage latency, index version, and generation mode. Secret-shaped values and question content are not logged.

The process-local metrics object is protected by a lock and retains at most `EKA_METRICS_WINDOW_SIZE` answer-path latency samples. It records all HTTP requests, successful answers, abstentions, server errors, hosted-provider fallbacks, median latency, p95 latency, uptime, and the current serving index version. Median is the p50. p95 is the nearest-rank tail observation: approximately 95 percent of sampled answer paths are at or below it.

These counters reset on process restart and are not aggregated across workers or replicas. The API intentionally runs one Uvicorn worker. The summary is deployment evidence for this prototype, not a monitoring backend, service-level objective, or durable audit record.

## Evaluation

The NASA questions are split into 34 development cases and 16 holdout cases. The development set covers direct questions, identifiers, version conflicts, absent facts, ambiguous questions, citation traps, and multi-document answers. It was used to choose the `0.34` evidence threshold.

The holdout was run after that threshold was recorded. It is no longer an unseen test set, so it is kept as a regression suite rather than used for further tuning. The two responsible-office extraction failures are documented in `results/holdout_notes.md`.

Evaluation separates retrieval quality from answer quality and latency. Retrieval terminology includes target document/section Recall@5, mean reciprocal rank (MRR), nDCG@5, and full-evidence rate. Safety and grounding terminology includes correct-abstention rate, unsupported-answer rate, version-selection accuracy, citation precision, citation completeness, and citation location accuracy.

Each evaluated question records retrieval, reranking, generation, and total milliseconds. Aggregate reports use median total latency (p50), p95 total latency, median retrieval latency, and median generation latency. The fast `retrieval_regression` pytest marker checks the frozen NASA result, source snapshot, and quality/performance gates without contacting a model provider. Replaying the holdout through `scripts/run_nasa_eval.py --split holdout --config improved --enforce-gates` exercises the actual deterministic pipeline against the locally rebuilt locked index.

The synthetic Meridian benchmark exercises two cases that public NASA files cannot provide: a role that must not retrieve a restricted document, and deliberately conflicting fictional policy versions. Its results are reported separately from NASA.

## Where the prototype stops

This design is intentionally file-backed and single-container. It is enough to demonstrate source updates, safe index replacement, hybrid retrieval, refusal behavior, a documented API, request correlation, operational counters, citations, and evaluation without introducing a queue or database.

A production enterprise system would need authenticated identities, a real access-control source, encrypted shared storage, scheduled source checks, deletion and revocation handling, durable multi-replica telemetry, audit retention, monitoring, and a larger evaluation set reviewed by policy owners. This repository does not claim to be that system.
