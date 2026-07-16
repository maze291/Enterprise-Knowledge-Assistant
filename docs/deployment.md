# Deployment and operations

## Status and claim boundary

Deployment status: **Publicly deployed, production-oriented prototype**.

- Base URL: [https://nasa-assistant-api.redmoss-c7a52234.eastus.azurecontainerapps.io](https://nasa-assistant-api.redmoss-c7a52234.eastus.azurecontainerapps.io)
- Interactive API documentation: [https://nasa-assistant-api.redmoss-c7a52234.eastus.azurecontainerapps.io/docs](https://nasa-assistant-api.redmoss-c7a52234.eastus.azurecontainerapps.io/docs)
- Health endpoint: [https://nasa-assistant-api.redmoss-c7a52234.eastus.azurecontainerapps.io/health](https://nasa-assistant-api.redmoss-c7a52234.eastus.azurecontainerapps.io/health)
- Deployment evidence: [GitHub Actions run 29480090371](https://github.com/maze291/Enterprise-Knowledge-Assistant/actions/runs/29480090371)

The managed HTTPS endpoint passed the workflow's neutral-revision smoke test, label promotion, and public-presentation verification on 2026-07-16. An independent rerun of `scripts/api_smoke_test.py --verify-public-presentation` also passed against the public URL. The verified deployment used service commit `abca3aee6dff58922c2c81026ebc527b75fee549` and index version `g-20260716073236-6c5340a2`.

The default local label is `Production-oriented portfolio prototype`. The deployment workflow first publishes that neutral label, verifies the JSON API contract, promotes the acceptance label, and then verifies the rendered label and disclaimer. If final verification fails, it restores the neutral label. This project is not a production enterprise system.

Every public surface must show this disclaimer:

> Independent portfolio project. Not affiliated with, sponsored by, or endorsed by NASA. Verify current directives in NASA NODIS before operational use.

The API landing page, OpenAPI description, and `/health` response expose the disclaimer. NASA document metadata and answers remain subject to the source snapshot and index version returned by the API.

## API contract

FastAPI publishes interactive documentation at `/docs` and the OpenAPI document at `/openapi.json`.

| Method | Path | Operational purpose |
| --- | --- | --- |
| `POST` | `/ask` | Run retrieval and generation, or abstain, against the loaded NASA index. |
| `GET` | `/health` | Confirm readiness, generation mode, service version, disclaimer, and index version. |
| `GET` | `/documents` | Inspect safe public metadata for the indexed documents. |
| `GET` | `/index-version` | Identify the loaded source snapshot and atomic index generation. |
| `GET` | `/metrics-summary` | Inspect bounded process-local counters and answer-path latency. |

`POST /ask` accepts JSON:

```json
{
  "question": "What does SWE-002 require?"
}
```

The response has exactly these top-level fields:

```json
{
  "answer": "...",
  "abstained": false,
  "citations": [
    {
      "number": 1,
      "document_id": "nasa:npr:7150-2d",
      "title": "NASA Software Engineering Requirements",
      "section": "...",
      "page": 12,
      "directive_number": "NPR 7150.2D",
      "source_url": "https://nodis3.gsfc.nasa.gov/...",
      "source_snapshot": "nasa-nodis-procedural-2026-07-13"
    }
  ],
  "retrieval_latency_ms": 0,
  "generation_latency_ms": 0,
  "index_version": "g-...",
  "request_id": "..."
}
```

An empty `citations` list is valid for an abstention. A client-supplied `X-Request-ID` is accepted when it contains 1-128 letters, digits, `.`, `_`, `:`, or `-`; otherwise the middleware creates a UUID. The selected ID is returned in both the response header and `/ask` body.

## Clean local startup

The locked NASA files and generated indexes are intentionally excluded from Git. A clean checkout restores only the 18 allow-listed files from the official `nodis3.gsfc.nasa.gov` host. Each restored file must match the SHA-256 hash and byte size in `sources/nasa.lock.json`; the original locked metadata is preserved.

The index build writes a staged generation, validates its document set, chunk IDs, dense-vector shape, finite values, and artifact hashes, then atomically updates `current.json`. A failed restore or build does not replace the last validated generation.

On Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-lock.txt

python scripts\sync_sources.py
python scripts\sync_and_index.py --variant heading
python scripts\index_status.py --variant heading

python -m eka.api
```

The defaults bind to `0.0.0.0:8000`, load `var/index/nasa/heading`, use the employee role, and keep generation fully offline. From a second terminal:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
python scripts\api_smoke_test.py --base-url http://127.0.0.1:8000
```

For direct Python startup, set non-default API values in the shell environment. `.env.local` is loaded by the optional generation-provider adapter, but the API's general runtime settings come from the process environment. Docker can consume the same template with `--env-file`.

## Environment variables

| Variable | Default | Meaning |
| --- | --- | --- |
| `EKA_HOST` | `0.0.0.0` | Uvicorn bind address. |
| `EKA_PORT` | `8000` | API port; managed-host `PORT` is used when `EKA_PORT` is unset. |
| `EKA_LOG_LEVEL` | `info` | API JSON log level. |
| `EKA_SERVICE_VERSION` | `local` | Build identifier, normally the commit SHA in deployment. |
| `EKA_DEPLOYMENT_LABEL` | `Production-oriented portfolio prototype` | Honest status shown by the landing page/OpenAPI surface. |
| `EKA_INDEX_ROOT` | `var/index/nasa` | Root containing NASA index variants. |
| `EKA_INDEX_VARIANT` | `heading` | Loaded index variant. |
| `EKA_ROLE` | `employee` | Fixed simulated retrieval role. |
| `EKA_METRICS_WINDOW_SIZE` | `10000` | Maximum retained answer-path latency samples. |
| `EKA_ENABLE_HOSTED_GENERATION` | `false` | Enables the optional OpenAI-compatible generator. |
| `EKA_LLM_TIMEOUT_SECONDS` | `15` | Hosted-provider timeout before extractive fallback. |
| `OPENAI_API_KEY` | unset | OpenAI credential; setting only this key selects provider defaults. |
| `EKA_LLM_BASE_URL` | unset | OpenAI-compatible provider base URL. |
| `EKA_LLM_MODEL` | unset | Hosted model or endpoint identifier. |
| `EKA_LLM_API_KEY` | unset | Non-OpenAI compatible-provider credential. |

Do not commit populated credentials. Offline extraction is the safest default and requires none.

## Docker startup

The Docker build restores the immutable NASA snapshot, validates the files, and builds the heading index inside the image. It does not depend on ignored artifacts from the developer's workstation.

```powershell
docker build --pull -t nasa-assistant:local .
docker run --rm --name nasa-assistant -p 8000:8000 nasa-assistant:local
```

Verify both the container health check and the public API behavior:

```powershell
docker inspect --format '{{json .State.Health}}' nasa-assistant
python scripts\api_smoke_test.py --base-url http://127.0.0.1:8000
```

Optional configuration can be supplied without baking it into the image:

```powershell
docker run --rm --name nasa-assistant -p 8000:8000 `
  --env-file .env.local `
  nasa-assistant:local
```

The service deliberately runs one Uvicorn worker because the loaded index and operational counters are process-local.

## Structured logs and request IDs

The API writes compact one-line JSON to standard output. It does not log question text, prompts, provider responses, API keys, authorization headers, or full environment values.

Key events are:

- `service_started` and `service_stopped` with service/index versions and corpus counts;
- `request_completed` with request ID, method, route, status, and duration;
- `request_failed` with request ID, duration, and exception type;
- `ask_completed` with answer/abstention status, citation count, support, per-stage latency, generation mode, and index version;
- `hosted_generation_fallback` with the provider failure type and failed-attempt latency.

Every completed response carries `X-Request-ID`. An unhandled server error also returns a small JSON body containing the same `request_id`, so a client-visible failure can be matched to its `request_failed` log without exposing exception details.

Example shape:

```json
{"timestamp":"2026-07-16T08:00:00.000Z","level":"info","event":"ask_completed","request_id":"smoke-...","answer_status":"answered","citation_count":1,"retrieval_latency_ms":38.4,"generation_latency_ms":6.2,"total_latency_ms":45.1,"index_version":"g-...","generation_mode":"extractive"}
```

## Metrics definitions

`GET /metrics-summary` returns operational evidence for the current process:

| Field | Definition |
| --- | --- |
| `request_count` | HTTP requests completed or terminated by an unhandled server exception. |
| `answer_count` | Successful `/ask` calls whose pipeline status is `answered`. |
| `abstention_count` | Successful `/ask` calls whose pipeline status is `abstained`. |
| `error_count` | Unhandled exceptions and responses with a 5xx status; expected 4xx validation failures are not service errors. |
| `error_rate` | `error_count / request_count`, or zero before any request. |
| `median_latency_ms` | Median, or p50, of retained `/ask` answer-path durations. |
| `p95_latency_ms` | Nearest-rank p95 of retained `/ask` answer-path durations. |
| `latency_sample_count` | Number of currently retained `/ask` latency samples. |
| `hosted_fallback_count` | Hosted-generation failures recovered by deterministic extraction. |
| `current_index_version` | Generation ID, source snapshot, or explicit unversioned fallback for the loaded index. |
| `started_at` / `uptime_seconds` | Process start time and monotonic uptime. |

These values reset when the process restarts, are bounded by `EKA_METRICS_WINDOW_SIZE`, and are not aggregated across workers or replicas. They are sufficient evidence for this single-container prototype, but they are not durable monitoring, an SLO, or an audit system.

## Retrieval regression and performance terminology

The deterministic path is the reproducible deployment baseline. It does not call a hosted model.

```powershell
# Fast CI check over the frozen result, source lock, and regression gates
python -m pytest -q -m retrieval_regression

# Full deterministic replay after restoring and building the locked index
python scripts\run_nasa_eval.py --split holdout --config improved --enforce-gates
```

The regression vocabulary is deliberately explicit:

- Recall@5 asks whether the labelled target document/section appears in the first five selected passages;
- MRR measures how early the first relevant passage appears;
- nDCG@5 rewards relevant targets near the top without rewarding duplicate chunks for the same target;
- full-evidence rate measures whether all labelled targets were recovered;
- correct-abstention and unsupported-answer rates measure refusal behavior;
- citation precision, completeness, and location accuracy measure grounding;
- version-selection accuracy checks that historical directives do not replace current ones.

Per-question timing separates retrieval, reranking, generation, and total answer-path milliseconds. Aggregate reports use median total latency (p50), p95 total latency, median retrieval latency, and median generation latency. The online `/ask` response publishes retrieval and generation stages, while `/metrics-summary` publishes answer-path p50 and p95. p95 is a tail-latency description, not a guarantee.

## Azure Container Apps deployment

Azure Container Apps is the intended managed container host because external ingress provides a managed HTTPS FQDN while the application remains a single container. Microsoft documents external ingress and FQDN verification in the [Container Apps quickstart](https://learn.microsoft.com/en-us/azure/container-apps/get-started).

Running the deployment workflow can create billable Azure resources, particularly Container Registry and the Container Apps environment. Review Azure pricing first and delete the resource group when the portfolio deployment is no longer needed.

The workflow remains a manual `workflow_dispatch`, but it exits before Azure sign-in unless the selected ref is `main` and the exact commit SHA already has a successful `CI` workflow run. This prevents an unverified branch from being promoted through the production environment.

### One-time Azure setup

1. Create the target resource group. Pre-creating it allows the deployment identity to be scoped to that group instead of the subscription.
2. Create a Microsoft Entra deployment identity and grant only the roles needed to manage resources and role assignments in that group. The checked-in workflow creates or reuses the registry, Container Apps environment, and Container App; assigns the app's managed identity `AcrPull`; and configures HTTPS-only external ingress.
3. Configure a federated identity credential whose subject is restricted to this repository's protected GitHub `production` environment.
4. Protect the GitHub `production` environment with an approval rule and set the three non-secret OIDC identifiers below.

The [Azure Container Apps GitHub Actions guide](https://learn.microsoft.com/en-us/azure/container-apps/github-actions) describes revision deployment and managed-identity registry pulls. The [Azure Login OIDC guide](https://learn.microsoft.com/en-us/azure/developer/github/connect-from-azure-openid-connect) describes the federated trust.

Store these non-secret identifiers as protected GitHub environment variables:

- `AZURE_CLIENT_ID`
- `AZURE_TENANT_ID`
- `AZURE_SUBSCRIPTION_ID`

At manual dispatch, supply the target resource group, Azure region, globally unique registry name, Container Apps environment name, Container App name, and image repository name as workflow inputs.

The workflow needs no Azure client secret and no `AZURE_CREDENTIALS` JSON. Its permissions should be limited to:

```yaml
permissions:
  actions: read
  contents: read
  id-token: write
```

OIDC login and deployment can use this shape:

```yaml
- uses: azure/login@v2
  with:
    client-id: ${{ vars.AZURE_CLIENT_ID }}
    tenant-id: ${{ vars.AZURE_TENANT_ID }}
    subscription-id: ${{ vars.AZURE_SUBSCRIPTION_ID }}

- name: Build and push immutable image
  shell: bash
  run: |
    az acr login --name "${{ vars.AZURE_ACR_NAME }}"
    IMAGE="${{ vars.AZURE_ACR_NAME }}.azurecr.io/nasa-assistant:${GITHUB_SHA}"
    docker build --pull --tag "$IMAGE" .
    docker push "$IMAGE"
    echo "IMAGE=$IMAGE" >> "$GITHUB_ENV"

- name: Publish neutral Container Apps revision
  shell: bash
  run: |
    az containerapp update \
      --name "${{ vars.AZURE_CONTAINER_APP_NAME }}" \
      --resource-group "${{ vars.AZURE_RESOURCE_GROUP }}" \
      --image "$IMAGE" \
      --set-env-vars \
        "EKA_SERVICE_VERSION=${GITHUB_SHA}" \
        "EKA_DEPLOYMENT_LABEL=Production-oriented portfolio prototype"

- name: Verify neutral managed HTTPS deployment
  shell: bash
  run: |
    FQDN="$(az containerapp show \
      --name "${{ vars.AZURE_CONTAINER_APP_NAME }}" \
      --resource-group "${{ vars.AZURE_RESOURCE_GROUP }}" \
      --query properties.configuration.ingress.fqdn \
      --output tsv)"
    echo "FQDN=${FQDN}" >> "$GITHUB_ENV"
    python scripts/api_smoke_test.py --base-url "https://${FQDN}"

- name: Promote and verify the public label
  shell: bash
  run: |
    az containerapp update \
      --name "${{ vars.AZURE_CONTAINER_APP_NAME }}" \
      --resource-group "${{ vars.AZURE_RESOURCE_GROUP }}" \
      --set-env-vars \
        "EKA_DEPLOYMENT_LABEL=Publicly deployed, production-oriented prototype"
    python scripts/api_smoke_test.py \
      --base-url "https://${FQDN}" \
      --verify-public-presentation
```

The checked-in workflow also restores the neutral label if the post-promotion presentation check fails. Use the commit SHA as the image tag so a deployment maps to one source revision. Protect the `production` GitHub environment with reviewers, restrict the federated credential to that environment, and scope Azure RBAC to the deployment resource group/registry rather than the subscription when possible.

Hosted generation is optional. If it is enabled, place the provider key in an Azure Container Apps secret or Key Vault reference and map it to `OPENAI_API_KEY` or `EKA_LLM_API_KEY`; never put it in source, a Docker layer, workflow YAML, or repository variable. The default deployed mode can remain deterministic and secret-free.

### Remote acceptance check

After a revision is ready, retrieve its FQDN and verify HTTPS:

```powershell
$Fqdn = az containerapp show `
  --name <container-app-name> `
  --resource-group <resource-group> `
  --query properties.configuration.ingress.fqdn `
  --output tsv

$BaseUrl = "https://$Fqdn"
Invoke-RestMethod "$BaseUrl/health"
python scripts\api_smoke_test.py --base-url $BaseUrl --verify-public-presentation
```

The smoke test checks readiness, non-empty documents, index-version agreement, the exact `/ask` schema, request-ID propagation, citations/abstention shape, and metrics fields. With `--verify-public-presentation`, it additionally requires the exact acceptance label and disclaimer as visible landing-page paragraphs and the exact disclaimer in `/health`. Record the public URL in the README only after this check passes. A health response alone is not enough.

## Hosted-generation failure fallback

When `EKA_ENABLE_HOSTED_GENERATION=true` and a provider is configured, `/health` reports `hosted-with-extractive-fallback`. A provider timeout, transport error, or invalid response is logged without prompt/output content; `hosted_fallback_count` increments; and the question is rerun through deterministic extraction. The `/ask` generation latency includes the failed hosted attempt plus fallback generation.

The fallback keeps the demonstration usable, but it is not a high-availability claim. If neither the provider nor the locked local index is available, startup or the request fails and the deployment must not be marked healthy.

## Reference implementations and what this project borrows

| Repository | Lesson used here | Deliberate boundary |
| --- | --- | --- |
| [Azure-Samples/azure-search-openai-demo](https://github.com/Azure-Samples/azure-search-openai-demo) | Deployment automation, environment-backed configuration, CI gates, managed-container ingress, and explicit operational documentation. | This project stays one FastAPI container with a local versioned index instead of reproducing the Azure sample's larger cloud stack. |
| [onyx-dot-app/onyx](https://github.com/onyx-dot-app/onyx) | FastAPI middleware, request correlation, structured operational events, and metrics vocabulary. | This project implements only the request-ID/log/summary evidence needed for five endpoints, not Onyx's multi-service product platform. |
| [NVIDIA-AI-Blueprints/rag](https://github.com/NVIDIA-AI-Blueprints/rag) | RAG evaluation language, staged latency, retrieval/grounding metrics, regression gates, and explicit performance terminology. | This project uses deterministic CPU retrieval and a small frozen benchmark, not GPU services or the blueprint's deployment topology. |

The point is deployment evidence, not architectural scale. A documented API, deterministic quality gates, one reproducible image, managed HTTPS, structured logs, request IDs, an honest fallback, and explicit limits provide the intended portfolio signal.
