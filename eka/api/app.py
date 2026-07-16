"""FastAPI application exposing the existing NASA RAG pipeline."""

from __future__ import annotations

import logging
import re
import time
import uuid
from contextlib import asynccontextmanager
from html import escape

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse

from ..config import NASA_IMPROVED
from ..index.store import Index, load_index
from ..rag.answer import answer
from ..rag.provider import generator_from_env
from .config import APISettings
from .logging import configure_logger, log_event, request_id_context
from .metrics import OperationalMetrics
from .models import (AskRequest, AskResponse, CitationResponse,
                     DocumentResponse, DocumentsResponse, HealthResponse,
                     IndexVersionResponse, MetricsSummaryResponse)

SERVICE_NAME = "NASA Policy Assistant API"
DISCLAIMER = (
    "Independent portfolio project. Not affiliated with, sponsored by, or endorsed by "
    "NASA. Verify current directives in NASA NODIS before operational use."
)
_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def _index_version(index: Index) -> str:
    return index.generation_id or index.source_snapshot or f"{index.variant}-unversioned"


def _generation_mode(generator) -> str:
    return "hosted-with-extractive-fallback" if generator is not None else "extractive"


class _TimedGenerator:
    """Measure only the provider call when a hosted attempt fails."""

    def __init__(self, delegate):
        self.delegate = delegate
        self.name = delegate.name
        self.elapsed_ms = 0.0

    def generate(self, system: str, user: str) -> str:
        started = time.perf_counter()
        try:
            return self.delegate.generate(system, user)
        finally:
            self.elapsed_ms = (time.perf_counter() - started) * 1000


def _safe_document(meta) -> DocumentResponse:
    return DocumentResponse(
        document_id=meta.doc_id,
        directive_number=meta.directive_number,
        title=meta.title,
        version=meta.version,
        status=meta.status,
        effective_date=meta.effective_date,
        expiration_date=meta.expiration_date,
        responsible_office=meta.responsible_office,
        source_url=meta.original_source_url,
        source_snapshot=meta.source_snapshot,
    )


def create_app(*, settings: APISettings | None = None, index: Index | None = None,
               generator=None) -> FastAPI:
    settings = settings or APISettings.from_env()
    logger = configure_logger(settings.log_level)
    metrics = OperationalMetrics(settings.metrics_window_size)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        loaded_index = index or load_index(settings.index_variant, root=settings.index_root)
        hosted_generator = generator
        if hosted_generator is None and settings.enable_hosted_generation:
            hosted_generator = generator_from_env()
        if hosted_generator is not None and hasattr(hosted_generator, "timeout"):
            hosted_generator.timeout = settings.provider_timeout_seconds
        application.state.index = loaded_index
        application.state.generator = hosted_generator
        log_event(
            logger,
            "service_started",
            service_version=settings.service_version,
            index_version=_index_version(loaded_index),
            document_count=len(loaded_index.docs),
            chunk_count=len(loaded_index.chunks),
            generation_mode=_generation_mode(hosted_generator),
        )
        yield
        log_event(logger, "service_stopped", index_version=_index_version(loaded_index))

    application = FastAPI(
        title=SERVICE_NAME,
        version=settings.service_version,
        summary=settings.deployment_label,
        description=(
            "A deliberately small, single-container API over a versioned NASA NODIS "
            "retrieval index. It reports citations, abstentions, per-stage latency, request "
            "IDs, and operational counters.\n\n**Disclaimer:** " + DISCLAIMER
        ),
        lifespan=lifespan,
    )
    application.state.metrics = metrics
    application.state.settings = settings

    @application.middleware("http")
    async def request_observability(request: Request, call_next):
        supplied_id = request.headers.get("X-Request-ID", "")
        request_id = supplied_id if _REQUEST_ID_RE.fullmatch(supplied_id) else str(uuid.uuid4())
        request.state.request_id = request_id
        token = request_id_context.set(request_id)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception as exc:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            route = getattr(request.scope.get("route"), "path", "unresolved")
            metrics.record_request(error=True)
            log_event(
                logger,
                "request_failed",
                level=logging.ERROR,
                method=request.method,
                route=route,
                duration_ms=duration_ms,
                exception_type=type(exc).__name__,
            )
            return JSONResponse(
                status_code=500,
                content={
                    "detail": "Internal server error",
                    "request_id": request_id,
                },
                headers={"X-Request-ID": request_id},
            )
        else:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            route = getattr(request.scope.get("route"), "path", "unmatched")
            metrics.record_request(error=response.status_code >= 500)
            response.headers["X-Request-ID"] = request_id
            log_event(
                logger,
                "request_completed",
                method=request.method,
                route=route,
                status_code=response.status_code,
                duration_ms=duration_ms,
            )
            return response
        finally:
            request_id_context.reset(token)

    @application.get("/", response_class=HTMLResponse, include_in_schema=False)
    def landing_page() -> HTMLResponse:
        version = escape(settings.service_version)
        return HTMLResponse(
            "<!doctype html><html><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<title>NASA Policy Assistant API</title>"
            "<style>body{font:16px system-ui;max-width:760px;margin:4rem auto;padding:0 1rem;"
            "line-height:1.55;color:#152238}code{background:#eef2f7;padding:.15rem .35rem}"
            ".notice{border-left:4px solid #e06c00;padding:.75rem 1rem;background:#fff7ed}</style>"
            "</head><body><h1>NASA Policy Assistant API</h1>"
            f"<p>{escape(settings.deployment_label)}.</p>"
            f"<p>Service version: <code>{version}</code></p>"
            "<p><a href='/docs'>Interactive API documentation</a> &middot; "
            "<a href='/health'>Health</a> &middot; <a href='/metrics-summary'>Metrics summary</a></p>"
            f"<p class='notice'><strong>Disclaimer:</strong> {escape(DISCLAIMER)}</p>"
            "</body></html>"
        )

    @application.post("/ask", response_model=AskResponse, tags=["assistant"])
    def ask_question(payload: AskRequest, request: Request) -> AskResponse:
        loaded_index: Index = request.app.state.index
        hosted_generator = request.app.state.generator
        started = time.perf_counter()
        failed_hosted_ms = 0.0
        used_fallback = False
        if hosted_generator is not None:
            timed_generator = _TimedGenerator(hosted_generator)
            try:
                result = answer(
                    loaded_index,
                    payload.question,
                    settings.role,
                    NASA_IMPROVED,
                    generator=timed_generator,
                    save_trace=False,
                )
            except Exception as exc:
                failed_hosted_ms = timed_generator.elapsed_ms
                used_fallback = True
                metrics.record_hosted_fallback()
                log_event(
                    logger,
                    "hosted_generation_fallback",
                    level=logging.WARNING,
                    exception_type=type(exc).__name__,
                    failed_provider_latency_ms=round(failed_hosted_ms, 2),
                )
                result = answer(
                    loaded_index,
                    payload.question,
                    settings.role,
                    NASA_IMPROVED,
                    generator=None,
                    save_trace=False,
                )
        else:
            result = answer(
                loaded_index,
                payload.question,
                settings.role,
                NASA_IMPROVED,
                generator=None,
                save_trace=False,
            )

        total_ms = (time.perf_counter() - started) * 1000
        generation_ms = float(result.timings["generation_ms"]) + failed_hosted_ms
        abstained = result.status == "abstained"
        metrics.record_ask(abstained=abstained, latency_ms=total_ms)
        version = _index_version(loaded_index)
        log_event(
            logger,
            "ask_completed",
            answer_status=result.status,
            citation_count=len(result.citations),
            support=result.support,
            retrieval_latency_ms=result.timings["retrieval_ms"],
            generation_latency_ms=round(generation_ms, 2),
            total_latency_ms=round(total_ms, 2),
            index_version=version,
            generation_mode="extractive-fallback" if used_fallback else result.generator,
        )
        citations = [
            CitationResponse(
                number=citation.n,
                document_id=citation.doc_id,
                title=citation.title,
                section=citation.heading,
                page=citation.page_start,
                directive_number=citation.directive_number,
                source_url=citation.original_source_url,
                source_snapshot=citation.source_snapshot,
            )
            for citation in result.citations
        ]
        return AskResponse(
            answer=result.text,
            abstained=abstained,
            citations=citations,
            retrieval_latency_ms=float(result.timings["retrieval_ms"]),
            generation_latency_ms=round(generation_ms, 2),
            index_version=version,
            request_id=request.state.request_id,
        )

    @application.get("/health", response_model=HealthResponse, tags=["operations"])
    def health(request: Request) -> HealthResponse:
        loaded_index: Index = request.app.state.index
        return HealthResponse(
            status="ok",
            service=SERVICE_NAME,
            service_version=settings.service_version,
            index_version=_index_version(loaded_index),
            generation_mode=_generation_mode(request.app.state.generator),
            disclaimer=DISCLAIMER,
        )

    @application.get("/documents", response_model=DocumentsResponse, tags=["index"])
    def documents(request: Request) -> DocumentsResponse:
        loaded_index: Index = request.app.state.index
        rows = sorted(
            (_safe_document(meta) for meta in loaded_index.docs.values()),
            key=lambda item: (item.directive_number, item.title, item.document_id),
        )
        return DocumentsResponse(
            document_count=len(rows),
            index_version=_index_version(loaded_index),
            documents=rows,
        )

    @application.get(
        "/index-version", response_model=IndexVersionResponse, tags=["index"]
    )
    def index_version(request: Request) -> IndexVersionResponse:
        loaded_index: Index = request.app.state.index
        return IndexVersionResponse(
            index_version=_index_version(loaded_index),
            generation_id=loaded_index.generation_id,
            source_snapshot=loaded_index.source_snapshot,
            variant=loaded_index.variant,
            document_count=len(loaded_index.docs),
            chunk_count=len(loaded_index.chunks),
        )

    @application.get(
        "/metrics-summary", response_model=MetricsSummaryResponse, tags=["operations"]
    )
    def metrics_summary(request: Request) -> MetricsSummaryResponse:
        loaded_index: Index = request.app.state.index
        return MetricsSummaryResponse(**metrics.summary(_index_version(loaded_index)))

    return application


app = create_app()
