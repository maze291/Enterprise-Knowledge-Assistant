"""Data contracts shared by the bounded source connectors."""

from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field


def content_sha256(content: bytes) -> str:
    """Return a stable lowercase SHA-256 digest for source bytes."""
    return hashlib.sha256(content).hexdigest()


def deterministic_source_id(authority: str, document_id: str, revision: str = "") -> str:
    """Create a readable source key without depending on filenames or discovery order."""
    def clean(value: str) -> str:
        return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")

    parts = [clean(authority), clean(document_id)]
    if revision:
        parts.append(clean(revision))
    return ":".join(part for part in parts if part)


@dataclass(frozen=True)
class SourceSpec:
    source_id: str
    stable_document_id: str
    title: str
    source_url: str
    content_url: str
    local_source_filename: str
    content_type: str
    directive_number: str = ""
    effective_date: str = ""
    expiration_date: str = ""
    cancellation_date: str = ""
    revision: str = ""
    status: str = "current"
    responsible_office: str = ""
    authority_type: str = "procedural_directive"
    supersedes: str = ""
    superseded_by: str = ""
    public_use_note: str = ""
    metadata_note: str = ""
    audience: tuple[str, ...] = ("all",)
    extra: dict = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict) -> "SourceSpec":
        required = {
            "source_id", "stable_document_id", "title", "source_url",
            "content_url", "local_source_filename", "content_type",
        }
        missing = sorted(required - set(data))
        if missing:
            raise ValueError(f"Source entry missing required fields: {', '.join(missing)}")
        known = set(cls.__dataclass_fields__)
        values = {key: value for key, value in data.items() if key in known}
        for key in ("effective_date", "expiration_date", "cancellation_date"):
            value = values.get(key)
            if value is not None and not isinstance(value, str):
                values[key] = value.isoformat() if hasattr(value, "isoformat") else str(value)
        values["audience"] = tuple(values.get("audience") or ("all",))
        values["extra"] = {key: value for key, value in data.items() if key not in known}
        return cls(**values)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["audience"] = list(self.audience)
        return data


@dataclass(frozen=True)
class SourceArtifact:
    spec: SourceSpec
    content: bytes
    retrieved_at: str
    content_hash: str

    @classmethod
    def from_content(cls, spec: SourceSpec, content: bytes, retrieved_at: str) -> "SourceArtifact":
        return cls(spec=spec, content=content, retrieved_at=retrieved_at,
                   content_hash=content_sha256(content))


@dataclass(frozen=True)
class FetchFailure:
    source_id: str
    failure_type: str
    message: str
    occurred_at: str
    retryable: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


class SnapshotLockedError(RuntimeError):
    """Raised when an operation would mutate a previously locked snapshot."""
