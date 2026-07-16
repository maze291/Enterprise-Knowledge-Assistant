"""Thread-safe, process-local operational counters and latency summaries."""

from __future__ import annotations

import math
import statistics
import threading
import time
from collections import deque
from datetime import datetime, timezone


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)]


class OperationalMetrics:
    """Bounded metrics window suitable for a one-worker portfolio service."""

    def __init__(self, window_size: int = 10_000):
        self._lock = threading.Lock()
        self._latencies_ms: deque[float] = deque(maxlen=window_size)
        self._started_monotonic = time.monotonic()
        self._started_at = _utc_now()
        self._request_count = 0
        self._answer_count = 0
        self._abstention_count = 0
        self._error_count = 0
        self._hosted_fallback_count = 0

    def record_request(self, *, error: bool = False) -> None:
        with self._lock:
            self._request_count += 1
            if error:
                self._error_count += 1

    def record_ask(self, *, abstained: bool, latency_ms: float) -> None:
        with self._lock:
            if abstained:
                self._abstention_count += 1
            else:
                self._answer_count += 1
            self._latencies_ms.append(float(latency_ms))

    def record_hosted_fallback(self) -> None:
        with self._lock:
            self._hosted_fallback_count += 1

    def summary(self, index_version: str) -> dict:
        with self._lock:
            latencies = list(self._latencies_ms)
            request_count = self._request_count
            answer_count = self._answer_count
            abstention_count = self._abstention_count
            error_count = self._error_count
            fallback_count = self._hosted_fallback_count
        return {
            "request_count": request_count,
            "answer_count": answer_count,
            "abstention_count": abstention_count,
            "error_count": error_count,
            "error_rate": round(error_count / request_count, 4) if request_count else 0.0,
            "median_latency_ms": round(statistics.median(latencies), 2) if latencies else 0.0,
            "p95_latency_ms": round(_p95(latencies), 2),
            "latency_sample_count": len(latencies),
            "hosted_fallback_count": fallback_count,
            "current_index_version": index_version,
            "started_at": self._started_at,
            "uptime_seconds": round(time.monotonic() - self._started_monotonic, 1),
        }
