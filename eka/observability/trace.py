"""Structured, inspectable query-decision traces."""

from __future__ import annotations

import json
import os
import re
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .redaction import redact

TRACE_SCHEMA_VERSION = 1
_IDENTIFIER_RE = re.compile(
    r"\b(?:NPR|NPD|NID)\s*\d{3,4}\.\d+[A-Z]?\b|\bSWE-\d+\b", re.IGNORECASE
)
_FACT_HINTS = (
    "effective date", "expiration date", "cancellation date", "responsible office",
    "requirement", "deadline", "eligibility", "approval", "role", "responsibility",
    "reporting", "retention", "telework", "travel", "leave", "access",
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def normalize_question(question: str) -> str:
    return re.sub(r"\s+", " ", question).strip()


def query_hints(question: str) -> dict:
    """Deterministic surface hints; explicitly not asserted as semantic truth."""
    normalized = normalize_question(question)
    identifiers = list(dict.fromkeys(match.upper() for match in _IDENTIFIER_RE.findall(normalized)))
    lowered = normalized.lower()
    fact = next((hint for hint in _FACT_HINTS if hint in lowered), "unspecified")
    return {
        "requested_identifiers": identifiers,
        "requested_fact_hint": fact,
        "interpretation_status": "deterministic_surface_heuristic_not_guaranteed_truth",
    }


class DecisionTrace:
    def __init__(self, *, question: str, role: str, config: dict,
                 source_snapshot: str = "", index_generation: str = ""):
        trace_id = f"trace-{uuid.uuid4()}"
        normalized = normalize_question(question)
        self.data = {
            "schema_version": TRACE_SCHEMA_VERSION,
            "trace_id": trace_id,
            "started_at": utc_now(),
            "query": {
                "normalized_question": normalized,
                **query_hints(normalized),
            },
            "access": {"role": role},
            "corpus": {
                "source_snapshot": source_snapshot or "unversioned-local-corpus",
                "index_generation": index_generation or "legacy-direct-index",
            },
            "config": config,
            "events": [],
        }

    @property
    def trace_id(self) -> str:
        return self.data["trace_id"]

    def event(self, stage: str, decision: str, details: dict | None = None,
              *, event_type: str = "deterministic_pipeline") -> None:
        if event_type not in {"deterministic_pipeline", "model_generated_interpretation"}:
            raise ValueError(f"Unknown trace event type: {event_type}")
        self.data["events"].append({
            "sequence": len(self.data["events"]) + 1,
            "event_type": event_type,
            "stage": stage,
            "decision": decision,
            "details": details or {},
        })

    def section(self, name: str, payload) -> None:
        self.data[name] = payload

    def finalize(self, *, status: str, abstention_reason: str,
                 timings: dict) -> dict:
        self.data["final"] = {
            "answer_status": status,
            "abstention_reason": abstention_reason,
            "timings_ms": timings,
        }
        self.data["completed_at"] = utc_now()
        return self.to_dict()

    def to_dict(self) -> dict:
        # JSON round-trip also guarantees the public trace contains only
        # serializable primitives.
        return json.loads(json.dumps(redact(self.data)))

    def save(self, directory: Path) -> Path:
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{self.trace_id}.json"
        fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                json.dump(self.to_dict(), handle, indent=2)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, path)
        finally:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
        return path
