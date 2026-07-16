"""Public request and response contracts."""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class AskRequest(BaseModel):
    question: str = Field(
        min_length=1,
        max_length=2_000,
        description="A question about the locked NASA NODIS document snapshot.",
        examples=["What does SWE-002 require?"],
    )

    @field_validator("question")
    @classmethod
    def question_must_contain_text(cls, value: str) -> str:
        normalized = " ".join(value.split())
        if not normalized:
            raise ValueError("question must contain non-whitespace text")
        return normalized


class CitationResponse(BaseModel):
    number: int
    document_id: str
    title: str
    section: str
    page: int | None
    directive_number: str
    source_url: str
    source_snapshot: str


class AskResponse(BaseModel):
    answer: str
    abstained: bool
    citations: list[CitationResponse]
    retrieval_latency_ms: float
    generation_latency_ms: float
    index_version: str
    request_id: str


class HealthResponse(BaseModel):
    status: str
    service: str
    service_version: str
    index_version: str
    generation_mode: str
    disclaimer: str


class DocumentResponse(BaseModel):
    document_id: str
    directive_number: str
    title: str
    version: str
    status: str
    effective_date: str
    expiration_date: str
    responsible_office: str
    source_url: str
    source_snapshot: str


class DocumentsResponse(BaseModel):
    document_count: int
    index_version: str
    documents: list[DocumentResponse]


class IndexVersionResponse(BaseModel):
    index_version: str
    generation_id: str
    source_snapshot: str
    variant: str
    document_count: int
    chunk_count: int


class MetricsSummaryResponse(BaseModel):
    request_count: int
    answer_count: int
    abstention_count: int
    error_count: int
    error_rate: float
    median_latency_ms: float
    p95_latency_ms: float
    latency_sample_count: int
    hosted_fallback_count: int
    current_index_version: str
    started_at: str
    uptime_seconds: float
