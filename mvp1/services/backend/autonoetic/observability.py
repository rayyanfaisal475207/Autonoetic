"""Trace IDs and structured log lines (MC6; QUAL-10).

* Each API request has a trace ID: the caller's ``X-Trace-Id`` when it is a short token, else
  a new one. The response returns it, outbox events committed by the request carry it, and the
  worker handling those events logs under it, so one ID follows a request through the queue.
* While a run is in progress its ID is set too (:func:`run_scope`).
* :class:`JsonFormatter` writes one JSON object per line with ``trace_id`` and ``run_id``
  (``null`` outside a request or run). Messages are our own codes and IDs, never user text
  (see ``autonoetic.logging_policy``).
"""

import json
import logging
import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from uuid import UUID, uuid4

TRACE_HEADER = "X-Trace-Id"
_TOKEN = re.compile(r"^[A-Za-z0-9_.:\-]{8,64}$")

_trace_id: ContextVar[str | None] = ContextVar("trace_id", default=None)
_run_id: ContextVar[str | None] = ContextVar("run_id", default=None)


def current_trace_id() -> str | None:
    return _trace_id.get()


def current_run_id() -> str | None:
    return _run_id.get()


def accept_trace_id(value: str | None) -> str:
    """The caller's trace ID if it is a plain token, else a new one."""
    if value and _TOKEN.match(value):
        return value
    return uuid4().hex


@contextmanager
def trace_scope(trace_id: str | None) -> Iterator[str]:
    tid = accept_trace_id(trace_id)
    token = _trace_id.set(tid)
    try:
        yield tid
    finally:
        _trace_id.reset(token)


@contextmanager
def run_scope(run_id: UUID) -> Iterator[None]:
    token = _run_id.set(str(run_id))
    try:
        yield
    finally:
        _run_id.reset(token)


class ContextFilter(logging.Filter):
    """Adds ``trace_id`` and ``run_id`` to every record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.trace_id = _trace_id.get()
        record.run_id = _run_id.get()
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        line = {
            "at": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname.lower(),
            "logger": record.name,
            "message": record.getMessage(),
            "trace_id": getattr(record, "trace_id", None),
            "run_id": getattr(record, "run_id", None),
        }
        if record.exc_info and record.exc_info[0] is not None:
            line["error"] = record.exc_info[0].__name__
        return json.dumps(line, separators=(",", ":"))


def configure_logging(level: int = logging.INFO) -> None:
    """JSON lines on the root logger for the API and worker processes (idempotent)."""
    root = logging.getLogger()
    for handler in root.handlers:
        if getattr(handler, "_autonoetic", False):
            return
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    handler.addFilter(ContextFilter())
    handler._autonoetic = True  # type: ignore[attr-defined]
    root.addHandler(handler)
    root.setLevel(level)
