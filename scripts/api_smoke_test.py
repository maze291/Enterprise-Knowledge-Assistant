"""Smoke-test a running NASA Assistant API using only the standard library."""

from __future__ import annotations

import argparse
import json
import time
import uuid
from html.parser import HTMLParser
from urllib.error import URLError
from urllib.request import Request, urlopen

PUBLIC_DEPLOYMENT_LABEL = "Publicly deployed, production-oriented prototype"
PUBLIC_DISCLAIMER = (
    "Independent portfolio project. Not affiliated with, sponsored by, or endorsed by "
    "NASA. Verify current directives in NASA NODIS before operational use."
)


class _ParagraphParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.paragraphs: list[str] = []
        self._current: list[str] | None = None

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag == "p":
            self._current = []

    def handle_data(self, data: str) -> None:
        if self._current is not None:
            self._current.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "p" and self._current is not None:
            self.paragraphs.append(" ".join("".join(self._current).split()))
            self._current = None


def request_json(base_url: str, path: str, *, payload: dict | None = None,
                 request_id: str | None = None, timeout: float = 15.0) -> tuple[dict, dict]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    if request_id:
        headers["X-Request-ID"] = request_id
    request = Request(
        f"{base_url.rstrip('/')}{path}",
        data=data,
        headers=headers,
        method="POST" if data is not None else "GET",
    )
    with urlopen(request, timeout=timeout) as response:
        body = json.loads(response.read().decode("utf-8"))
        response_headers = {key.lower(): value for key, value in response.headers.items()}
    return body, response_headers


def request_text(base_url: str, path: str, *, timeout: float = 15.0) -> str:
    request = Request(
        f"{base_url.rstrip('/')}{path}",
        headers={"Accept": "text/html"},
        method="GET",
    )
    with urlopen(request, timeout=timeout) as response:
        return response.read().decode("utf-8")


def wait_until_ready(base_url: str, timeout: float) -> dict:
    deadline = time.monotonic() + timeout
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            health, _ = request_json(base_url, "/health", timeout=5.0)
            if health.get("status") == "ok":
                return health
        except (OSError, URLError, ValueError) as exc:
            last_error = exc
        time.sleep(1.0)
    raise RuntimeError(f"API did not become ready within {timeout}s: {last_error}")


def _assert_public_presentation(landing_html: str) -> None:
    parser = _ParagraphParser()
    parser.feed(landing_html)
    expected_label = f"{PUBLIC_DEPLOYMENT_LABEL}."
    expected_disclaimer = f"Disclaimer: {PUBLIC_DISCLAIMER}"
    if expected_label not in parser.paragraphs:
        raise AssertionError("Landing page does not show the exact public deployment label")
    if expected_disclaimer not in parser.paragraphs:
        raise AssertionError("Landing page does not show the required NASA disclaimer")


def wait_until_public_presentation(base_url: str, timeout: float) -> None:
    deadline = time.monotonic() + timeout
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            _assert_public_presentation(request_text(base_url, "/", timeout=5.0))
            return
        except (OSError, URLError, UnicodeError, AssertionError) as exc:
            last_error = exc
        time.sleep(1.0)
    raise RuntimeError(
        f"Public deployment presentation was not ready within {timeout}s: {last_error}"
    )


def run_smoke(base_url: str, startup_timeout: float,
              verify_public_presentation: bool = False) -> dict:
    health = wait_until_ready(base_url, startup_timeout)
    documents, _ = request_json(base_url, "/documents")
    version, _ = request_json(base_url, "/index-version")
    smoke_request_id = f"smoke-{uuid.uuid4()}"
    asked, headers = request_json(
        base_url,
        "/ask",
        payload={"question": "What does SWE-002 require?"},
        request_id=smoke_request_id,
    )
    metrics, _ = request_json(base_url, "/metrics-summary")

    required_ask_fields = {
        "answer", "abstained", "citations", "retrieval_latency_ms",
        "generation_latency_ms", "index_version", "request_id",
    }
    if health["index_version"] != version["index_version"]:
        raise AssertionError("Health and index-version endpoints disagree")
    if documents["document_count"] < 1:
        raise AssertionError("Documents endpoint returned an empty index")
    if set(asked) != required_ask_fields:
        raise AssertionError(f"Unexpected /ask schema: {sorted(asked)}")
    if asked["request_id"] != smoke_request_id:
        raise AssertionError("/ask did not preserve the supplied request ID")
    if headers.get("x-request-id") != smoke_request_id:
        raise AssertionError("X-Request-ID response header is missing")
    if asked["index_version"] != version["index_version"]:
        raise AssertionError("/ask reported a different index version")
    if asked["abstained"] or not asked["citations"]:
        raise AssertionError("Known-answer smoke question did not return cited evidence")
    for field in (
        "request_count", "answer_count", "abstention_count", "error_count",
        "median_latency_ms", "p95_latency_ms", "current_index_version",
    ):
        if field not in metrics:
            raise AssertionError(f"Metrics summary is missing {field}")
    if verify_public_presentation:
        if health.get("disclaimer") != PUBLIC_DISCLAIMER:
            raise AssertionError("Health endpoint does not expose the exact NASA disclaimer")
        wait_until_public_presentation(base_url, startup_timeout)
    result = {
        "status": "PASS",
        "base_url": base_url,
        "index_version": version["index_version"],
        "document_count": documents["document_count"],
        "ask_abstained": asked["abstained"],
        "citation_count": len(asked["citations"]),
    }
    if verify_public_presentation:
        result["public_presentation"] = "PASS"
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--startup-timeout", type=float, default=60.0)
    parser.add_argument(
        "--verify-public-presentation",
        action="store_true",
        help="require the exact public deployment label and NASA disclaimer on the landing page",
    )
    args = parser.parse_args()
    print(json.dumps(run_smoke(
        args.base_url,
        args.startup_timeout,
        verify_public_presentation=args.verify_public_presentation,
    ), indent=2))


if __name__ == "__main__":
    main()
