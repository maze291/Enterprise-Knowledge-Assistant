# Enterprise Knowledge Assistant

This is a small search and question-answering system for NASA policy documents. I built it to explore the parts of retrieval-augmented generation that are easy to skip in a demo: source versioning, repeatable indexing, citations, refusal behavior, and evaluation.

The working corpus contains 18 documents from NASA's Online Directives Information System (NODIS). Fifteen are current directives and three are historical predecessors kept for version-selection tests. The default answer path runs locally with BM25, latent semantic analysis (LSA), and an extractive answer generator. A hosted model is optional.

This is a portfolio project, not a NASA service. Check the current NODIS source before relying on a directive. It is not a production enterprise system.

Deployment status: **Publicly deployed, production-oriented prototype** at [nasa-assistant-api.redmoss-c7a52234.eastus.azurecontainerapps.io](https://nasa-assistant-api.redmoss-c7a52234.eastus.azurecontainerapps.io). The managed HTTPS deployment passed the repository's remote API and public-presentation smoke tests. It remains an independent portfolio prototype, not a production enterprise system.

## What it does

For each question, the application:

1. searches both exact terms and semantic matches;
2. combines the two rankings and prefers current policy versions;
3. checks whether the retrieved passages actually support the requested fact;
4. returns an answer with page or section citations, or declines to answer;
5. records a trace showing retrieval scores, filters, the support decision, and citation checks.

The source synchronizer keeps the downloaded files separate from the source manifest and lockfile. If a document changes, its SHA-256 content hash changes. A rebuild is staged as a new index generation and becomes active only after validation, so a failed update does not replace the last working index.

The repository also contains a synthetic company-policy corpus called Meridian. It exists only as a test fixture for access filtering and adversarial questions; it is not presented as real company data.

## Results

The NASA evaluation has 34 development questions and a 16-question holdout. The evidence threshold was selected on the development set before the holdout was run.

| Metric | Development | Holdout |
| --- | ---: | ---: |
| Target document/section Recall@5 | 0.923 | 1.000 |
| MRR | 0.867 | 0.958 |
| Answer correctness | 0.897 | 0.875 |
| Correct abstention rate | 1.000 | 1.000 |
| Unsupported-answer rate | 0.000 | 0.000 |
| Citation location accuracy | 0.578 | 0.596 |

Recall@5 measures whether the labelled document or section appeared in the first five results. It does not mean every retrieved passage contained the answer.

Two holdout questions failed. The system found the right directives for NPR 1441.1E and NPR 1600.1A, but selected the wrong passages for their responsible offices. Those cases remain in the saved result. See [the holdout notes](results/holdout_notes.md) and [the full result](results/nasa_holdout_improved.json).

The holdout has now been inspected, so I use it for regression checks only. Future retrieval changes need new test cases and a new holdout.

Latency is reported by stage. Retrieval latency includes candidate retrieval and reranking; generation latency covers either hosted generation or deterministic extractive composition; total latency covers the complete answer path. Median latency is the p50, while p95 describes the slower tail. These measurements characterize this prototype and its frozen benchmark, not a service-level objective.

## API

The FastAPI service exposes the NASA assistant through a documented, single-container HTTP API. Interactive OpenAPI documentation is available at `/docs` while the service is running.

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/ask` | Answer or abstain with citations, stage latency, index version, and request ID. |
| `GET` | `/health` | Readiness, service version, generation mode, disclaimer, and serving index version. |
| `GET` | `/documents` | Safe public metadata for the documents in the loaded index. |
| `GET` | `/index-version` | Source snapshot, active generation, variant, and corpus counts. |
| `GET` | `/metrics-summary` | Process-local request, answer, abstention, error, fallback, and latency summary. |

`POST /ask` accepts:

```json
{
  "question": "What does SWE-002 require?"
}
```

Its public response contract is exactly:

```json
{
  "answer": "...",
  "abstained": false,
  "citations": [],
  "retrieval_latency_ms": 0,
  "generation_latency_ms": 0,
  "index_version": "...",
  "request_id": "..."
}
```

Clients may supply `X-Request-ID`; valid values are echoed in the response header and body. Otherwise the service creates a UUID. Request logs are structured JSON and deliberately omit question text.

## Run it locally

The reference environment is Windows with Python 3.10.11.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-lock.txt
python scripts\sync_sources.py
python scripts\sync_and_index.py --variant heading
python -m eka.api
```

In another terminal, run the end-to-end API smoke test:

```powershell
python scripts\api_smoke_test.py --base-url http://127.0.0.1:8000
```

The health endpoint is `http://127.0.0.1:8000/health` and the interactive API documentation is `http://127.0.0.1:8000/docs`. The API runs deterministic extractive generation by default, so it needs no secret.

The Streamlit inspection interface remains available separately:

```powershell
python -m streamlit run app.py
```

Press `Ctrl+C` in the terminal to stop either server. Run `deactivate` when you are finished with the virtual environment.

The app has three pages:

- **Ask** shows the answer, citations, supporting passages, and an optional trace.
- **Documents** lists the corpus and the active index generation.
- **Evaluation** displays the saved NASA and synthetic benchmark results.

Once the files in `corpus/nasa/raw/` are present, indexing, evaluation, and answering work offline.

### Run with Docker

The image performs a clean, hash-verified restoration of the locked NASA snapshot and builds the validated heading index during the image build.

```powershell
docker build --pull -t nasa-assistant:local .
docker run --rm --name nasa-assistant -p 8000:8000 nasa-assistant:local
```

Then run:

```powershell
python scripts\api_smoke_test.py --base-url http://127.0.0.1:8000
```

Use `--env-file .env.local` only when optional hosted generation or non-default API settings are needed. `.env.local` is ignored by Git and Docker.

## Useful commands

```powershell
# Ask from the command line
python scripts\ask.py "What does SWE-002 require?" --corpus nasa

# Verify or rebuild the active indexes
python scripts\index_status.py --variant heading
python scripts\sync_and_index.py --variant heading --force-rebuild

# Run the test suite
python -m pytest -q

# Basic formatting/lint gate
python -m ruff check .

# Fast deterministic gate over the frozen NASA result and source lock
python -m pytest -q -m retrieval_regression

# Re-run development evaluation
python scripts\run_nasa_eval.py --split development --config improved

# Re-run the existing holdout as a regression check
python scripts\run_nasa_eval.py --split holdout --config improved --enforce-gates

# Smoke-test a running API
python scripts\api_smoke_test.py --base-url http://127.0.0.1:8000
```

To download and verify the allow-listed NASA files again:

```powershell
python scripts\sync_sources.py
```

The synchronizer accepts only the official NASA host and the 18 entries in `sources/nasa.yaml`. `sources/nasa.lock.json` records the filenames, URLs, sizes, retrieval times, and hashes for the saved snapshot. More detail is in [Rebuilding the NASA corpus](docs/reproducibility.md).

## Project structure

```text
app.py                 Streamlit interface
eka/api/               FastAPI service, contracts, request IDs, logs, and metrics
eka/                   ingestion, retrieval, answering, tracing, and evaluation code
sources/               NASA source manifest and lockfile
corpus_src/            synthetic policy fixtures used by access-control tests
eval/                  development, holdout, and synthetic evaluation questions
results/               saved evaluation output and comparison summaries
scripts/               source, index, query, and evaluation commands
tests/                 unit and integration tests
docs/                  architecture, reproducibility, and deployment notes
outputs/               portfolio presentation
```

The design is described in [How the system works](docs/architecture.md). Local containers, operational evidence, and the Azure Container Apps path are covered in [Deployment and operations](docs/deployment.md). The presentation is [enterprise-knowledge-policy-assistant.pptx](outputs/enterprise-knowledge-policy-assistant.pptx).

## Limits

- The NASA corpus is deliberately small and may become stale.
- The local LSA model is transparent and inexpensive, but it is not a state-of-the-art embedding model.
- Citation precision and citation location still have room to improve.
- The Meridian roles are simulated test inputs, not real authentication or authorization.
- Runtime counters and latency samples are bounded and process-local. They reset on restart and are not a replacement for a monitoring platform or durable audit store.
- The file-backed lifecycle and single-worker API are appropriate for this portfolio prototype. A production enterprise system would need shared storage, identity, multi-replica metrics aggregation, monitoring, retention rules, and policy-owner review.
- The evaluation sets were written for this project and are too small to support broad production claims.

NASA material is generally public-use U.S. government content, but NASA names, marks, and third-party material may have separate restrictions. This project is not affiliated with or endorsed by NASA.
