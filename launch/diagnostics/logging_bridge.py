"""Run-scoped logging handlers that never configure the host/root logger."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from .session import DiagnosticSession, active_call_id, active_session


_FORMAT = "%(asctime)s.%(msecs)03d | %(levelname)-8s | %(name)s | %(message)s"
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


class _SessionFilter(logging.Filter):
    def __init__(self, session: DiagnosticSession) -> None:
        super().__init__()
        self.session = session

    def filter(self, record: logging.LogRecord) -> bool:
        return active_session.get() is self.session


class WebSocketLogHandler(logging.Handler):
    """Convert launch records to queued session events; performs no network I/O."""

    def __init__(self, session: DiagnosticSession) -> None:
        super().__init__(logging.DEBUG)
        self.session = session
        self.addFilter(_SessionFilter(session))

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.session.emit(
                "log",
                level=record.levelname,
                logger=record.name,
                message=record.getMessage(),
                call_id=active_call_id.get(),
            )
        except Exception:
            self.handleError(record)


class LoggingScope:
    """Own exact handler instances and the logger-level change for one run."""

    def __init__(self, logger: logging.Logger, previous_level: int,
                 handlers: list[logging.Handler]) -> None:
        self.logger = logger
        self.previous_level = previous_level
        self.handlers = handlers
        self.closed = False

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        try:
            for handler in self.handlers:
                self.logger.removeHandler(handler)
                try:
                    handler.flush()
                except Exception:
                    pass
                try:
                    handler.close()
                except Exception:
                    pass
        finally:
            self.logger.setLevel(self.previous_level)


def configure_run_logging(session: DiagnosticSession, *, ui: bool,
                          logging_file: bool) -> LoggingScope:
    """Attach only this run's handlers to the package logger."""
    logger = logging.getLogger("launch")
    previous_level = logger.level
    handlers: list[logging.Handler] = []
    session_filter = _SessionFilter(session)

    if logging_file:
        log_dir = Path.cwd() / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(
            log_dir / f"launch-{session.run_id}.log", mode="a", encoding="utf-8"
        )
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(logging.Formatter(_FORMAT, datefmt=_DATE_FORMAT))
        file_handler.addFilter(session_filter)
        handlers.append(file_handler)

    if ui:
        handlers.append(WebSocketLogHandler(session))

    try:
        logger.setLevel(logging.DEBUG)
        for handler in handlers:
            logger.addHandler(handler)
    except Exception:
        for handler in handlers:
            logger.removeHandler(handler)
            handler.close()
        logger.setLevel(previous_level)
        raise
    return LoggingScope(logger, previous_level, handlers)
