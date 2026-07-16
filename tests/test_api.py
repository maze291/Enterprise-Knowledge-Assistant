from fastapi.testclient import TestClient

from eka.api.app import DISCLAIMER, create_app
from eka.api.config import APISettings
from eka.index.store import Index


def _versioned_index(fixture_index) -> Index:
    return Index(
        variant=fixture_index.variant,
        chunks=fixture_index.chunks,
        docs=fixture_index.docs,
        dense=fixture_index.dense,
        embedder=fixture_index.embedder,
        bm25=fixture_index.bm25,
        source_snapshot="fixture-snapshot",
        generation_id="g-api-test",
    )


def _settings(**overrides) -> APISettings:
    values = {
        "service_version": "test-sha",
        "enable_hosted_generation": False,
    }
    values.update(overrides)
    return APISettings(**values)


def test_operational_and_index_endpoints_are_documented_and_safe(fixture_index):
    app = create_app(settings=_settings(), index=_versioned_index(fixture_index))
    with TestClient(app) as client:
        health = client.get("/health")
        documents = client.get("/documents")
        version = client.get("/index-version")
        landing = client.get("/")
        openapi = client.get("/openapi.json")

    assert health.status_code == 200
    assert health.json() == {
        "status": "ok",
        "service": "NASA Policy Assistant API",
        "service_version": "test-sha",
        "index_version": "g-api-test",
        "generation_mode": "extractive",
        "disclaimer": DISCLAIMER,
    }
    assert documents.status_code == 200
    payload = documents.json()
    assert payload["document_count"] == len(fixture_index.docs)
    assert payload["index_version"] == "g-api-test"
    assert all("source_path" not in document for document in payload["documents"])
    assert version.json() == {
        "index_version": "g-api-test",
        "generation_id": "g-api-test",
        "source_snapshot": "fixture-snapshot",
        "variant": "heading",
        "document_count": len(fixture_index.docs),
        "chunk_count": len(fixture_index.chunks),
    }
    assert DISCLAIMER in landing.text
    assert {
        "/ask", "/health", "/documents", "/index-version", "/metrics-summary"
    }.issubset(openapi.json()["paths"])


def test_ask_contract_request_id_and_metrics(fixture_index):
    app = create_app(settings=_settings(), index=_versioned_index(fixture_index))
    with TestClient(app) as client:
        answered = client.post(
            "/ask",
            headers={"X-Request-ID": "portfolio-smoke-001"},
            json={"question": "How much is the widget stipend?"},
        )
        abstained = client.post(
            "/ask",
            json={"question": "What is the lunar cafeteria launch password?"},
        )
        metrics = client.get("/metrics-summary")

    assert answered.status_code == 200
    payload = answered.json()
    assert set(payload) == {
        "answer",
        "abstained",
        "citations",
        "retrieval_latency_ms",
        "generation_latency_ms",
        "index_version",
        "request_id",
    }
    assert payload["abstained"] is False
    assert "$150" in payload["answer"]
    assert payload["citations"]
    assert payload["index_version"] == "g-api-test"
    assert payload["request_id"] == "portfolio-smoke-001"
    assert answered.headers["X-Request-ID"] == "portfolio-smoke-001"
    assert abstained.status_code == 200
    assert abstained.json()["abstained"] is True

    summary = metrics.json()
    assert summary["answer_count"] == 1
    assert summary["abstention_count"] == 1
    assert summary["error_count"] == 0
    assert summary["latency_sample_count"] == 2
    assert summary["median_latency_ms"] > 0
    assert summary["p95_latency_ms"] >= summary["median_latency_ms"]
    assert summary["current_index_version"] == "g-api-test"


class _UnavailableGenerator:
    name = "unavailable-test-provider"
    timeout = 90.0

    def generate(self, system: str, user: str) -> str:
        raise TimeoutError("simulated provider outage")


def test_hosted_generation_failure_falls_back_to_extractive(fixture_index):
    generator = _UnavailableGenerator()
    app = create_app(
        settings=_settings(enable_hosted_generation=True, provider_timeout_seconds=0.25),
        index=_versioned_index(fixture_index),
        generator=generator,
    )
    with TestClient(app) as client:
        response = client.post(
            "/ask", json={"question": "How much is the widget stipend?"}
        )
        metrics = client.get("/metrics-summary")
        health = client.get("/health")

    assert response.status_code == 200
    assert response.json()["abstained"] is False
    assert "$150" in response.json()["answer"]
    assert metrics.json()["hosted_fallback_count"] == 1
    assert health.json()["generation_mode"] == "hosted-with-extractive-fallback"
    assert generator.timeout == 0.25


def test_invalid_question_is_rejected_without_counting_service_error(fixture_index):
    app = create_app(settings=_settings(), index=_versioned_index(fixture_index))
    with TestClient(app) as client:
        response = client.post("/ask", json={"question": "   "})
        metrics = client.get("/metrics-summary")

    assert response.status_code == 422
    assert response.headers["X-Request-ID"]
    assert metrics.json()["error_count"] == 0


def test_unhandled_error_returns_correlatable_request_id(fixture_index):
    app = create_app(settings=_settings(), index=_versioned_index(fixture_index))

    @app.get("/_test-failure", include_in_schema=False)
    def fail_for_test():
        raise RuntimeError("simulated internal failure")

    with TestClient(app) as client:
        response = client.get(
            "/_test-failure", headers={"X-Request-ID": "failure-correlation-001"}
        )
        metrics = client.get("/metrics-summary")

    assert response.status_code == 500
    assert response.headers["X-Request-ID"] == "failure-correlation-001"
    assert response.json() == {
        "detail": "Internal server error",
        "request_id": "failure-correlation-001",
    }
    assert metrics.json()["error_count"] == 1


def test_environment_settings_support_managed_host_port(monkeypatch, tmp_path):
    monkeypatch.setenv("PORT", "9000")
    monkeypatch.setenv("EKA_INDEX_ROOT", str(tmp_path))
    monkeypatch.setenv("EKA_ENABLE_HOSTED_GENERATION", "true")
    monkeypatch.setenv("EKA_LLM_TIMEOUT_SECONDS", "4.5")
    monkeypatch.setenv("EKA_SERVICE_VERSION", "commit-abc")
    monkeypatch.setenv(
        "EKA_DEPLOYMENT_LABEL", "Publicly deployed, production-oriented prototype"
    )

    settings = APISettings.from_env()

    assert settings.port == 9000
    assert settings.index_root == tmp_path
    assert settings.enable_hosted_generation is True
    assert settings.provider_timeout_seconds == 4.5
    assert settings.service_version == "commit-abc"
    assert settings.deployment_label == "Publicly deployed, production-oriented prototype"
