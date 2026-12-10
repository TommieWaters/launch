"""Thread-safe, run-scoped diagnostic event recording."""

from __future__ import annotations

import contextvars
import json
import threading
import uuid
from datetime import datetime, timezone
from typing import Any


active_session: contextvars.ContextVar[DiagnosticSession | None] = contextvars.ContextVar(
    "launch_diagnostic_session", default=None
)
active_call_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "launch_diagnostic_call_id", default=None
)


class DiagnosticSession:
    """Owns a run ID and an immutable-at-emission event history."""

    def __init__(self) -> None:
        self.run_id = uuid.uuid4().hex
        self._lock = threading.RLock()
        self._sequence = 0
        self._events: list[str] = []
        self.finished = False

    def emit(self, event_type: str, **fields: Any) -> dict[str, Any]:
        """Append a JSON-safe frozen event and return a detached copy."""
        with self._lock:
            self._sequence += 1
            event = {
                "type": event_type,
                "run_id": self.run_id,
                "seq": self._sequence,
                "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                **fields,
            }
            # Normalize SDK objects and freeze the exact event state now, not at replay.
            frozen = json.dumps(event, ensure_ascii=False, default=str)
            self._events.append(frozen)
            return json.loads(frozen)

    def emit_snapshot(self, phase: str, call_id: str, tool_name: str, probe: Any,
                      error: str | None = None) -> None:
        """Capture Probe.get_input_list(); capture failures never escape."""
        try:
            state = probe.get_input_list()
            encoded_state = json.dumps(state, ensure_ascii=False, default=str)
            self.emit(phase, call_id=call_id, tool_name=tool_name,
                      state=json.loads(encoded_state), **({"error": error} if error else {}))
        except Exception as exc:
            self.emit("snapshot_error", phase=phase, call_id=call_id,
                      tool_name=tool_name, error=f"{type(exc).__name__}: {exc}"[:500])

    def events_after(self, sequence: int) -> list[dict[str, Any]]:
        """Return detached events after a sequence, preserving append order."""
        with self._lock:
            # Sequence numbers start at one and are contiguous with append positions.
            return [json.loads(item) for item in self._events[max(0, sequence):]]

    @property
    def last_sequence(self) -> int:
        with self._lock:
            return self._sequence

    @property
    def is_finished(self) -> bool:
        with self._lock:
            return self.finished

    def finish(self) -> None:
        with self._lock:
            if not self.finished:
                self.emit("run_finished")
                self.finished = True
