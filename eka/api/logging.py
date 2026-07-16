"""Small JSON logger with request correlation and no query-content logging."""

from __future__ import annotations

import contextvars
import json
import logging
from datetime import datetime, timezone

request_id_context: contextvars.ContextVar[str] = contextvars.ContextVar(
    "eka_request_id", default=""
)


class JSONFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace(
                "+00:00", "Z"
            ),
            "level": record.levelname.lower(),
            "event": getattr(record, "event", record.getMessage()),
        }
        request_id = request_id_context.get()
        if request_id:
            payload["request_id"] = request_id
        payload.update(getattr(record, "structured_fields", {}))
        return json.dumps(payload, separators=(",", ":"), default=str)


def configure_logger(level: str) -> logging.Logger:
    logger = logging.getLogger("eka.api")
    logger.setLevel(level.upper())
    logger.propagate = False
    if not any(getattr(handler, "eka_json_handler", False) for handler in logger.handlers):
        handler = logging.StreamHandler()
        handler.eka_json_handler = True
        handler.setFormatter(JSONFormatter())
        logger.addHandler(handler)
    return logger


def log_event(logger: logging.Logger, event: str, *, level: int = logging.INFO,
              **fields) -> None:
    logger.log(
        level,
        event,
        extra={"event": event, "structured_fields": fields},
    )
