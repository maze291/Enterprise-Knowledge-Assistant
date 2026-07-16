"""Environment-backed configuration for the single-container API."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from ..config import NASA_INDEX_DIR


def _env_bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} must be a boolean value")


def _positive_int(name: str, value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise ValueError(f"{name} must be greater than zero")
    return parsed


def _positive_float(name: str, value: str) -> float:
    parsed = float(value)
    if parsed <= 0:
        raise ValueError(f"{name} must be greater than zero")
    return parsed


@dataclass(frozen=True)
class APISettings:
    host: str = "0.0.0.0"
    port: int = 8000
    log_level: str = "info"
    index_root: Path = NASA_INDEX_DIR
    index_variant: str = "heading"
    role: str = "employee"
    enable_hosted_generation: bool = False
    provider_timeout_seconds: float = 15.0
    metrics_window_size: int = 10_000
    service_version: str = "local"
    deployment_label: str = "Production-oriented portfolio prototype"

    @classmethod
    def from_env(cls) -> "APISettings":
        port_text = os.environ.get("EKA_PORT") or os.environ.get("PORT") or "8000"
        return cls(
            host=os.environ.get("EKA_HOST", "0.0.0.0"),
            port=_positive_int("EKA_PORT/PORT", port_text),
            log_level=os.environ.get("EKA_LOG_LEVEL", "info").lower(),
            index_root=Path(os.environ.get("EKA_INDEX_ROOT", str(NASA_INDEX_DIR))),
            index_variant=os.environ.get("EKA_INDEX_VARIANT", "heading"),
            role=os.environ.get("EKA_ROLE", "employee"),
            enable_hosted_generation=_env_bool("EKA_ENABLE_HOSTED_GENERATION", False),
            provider_timeout_seconds=_positive_float(
                "EKA_LLM_TIMEOUT_SECONDS",
                os.environ.get("EKA_LLM_TIMEOUT_SECONDS", "15"),
            ),
            metrics_window_size=_positive_int(
                "EKA_METRICS_WINDOW_SIZE",
                os.environ.get("EKA_METRICS_WINDOW_SIZE", "10000"),
            ),
            service_version=os.environ.get("EKA_SERVICE_VERSION", "local"),
            deployment_label=os.environ.get(
                "EKA_DEPLOYMENT_LABEL", "Production-oriented portfolio prototype"
            ),
        )
