"""Loopback-only HTTP/WebSocket server for a diagnostic session."""

from __future__ import annotations

import asyncio
import contextvars
import json
import threading
from pathlib import Path
from typing import Any

from websockets.asyncio.server import serve
from websockets.datastructures import Headers
from websockets.http11 import Response


_PAGE = Path(__file__).with_name("static") / "index.html"


class DiagnosticServer:
    """Serve a dashboard and sequence-ordered session replay on an ephemeral port."""

    def __init__(self, session: Any) -> None:
        self.session = session
        self.port: int | None = None
        self._ready = threading.Event()
        context = contextvars.copy_context()
        self._thread = threading.Thread(
            target=context.run, args=(self._thread_main,),
            name="launch-diagnostics", daemon=True,
        )
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop: asyncio.Event | None = None
        self._error: BaseException | None = None

    def start(self, timeout: float = 5.0) -> int:
        self._thread.start()
        if not self._ready.wait(timeout):
            self.close()
            raise TimeoutError("Timed out while starting the local diagnostics server.")
        if self._error is not None:
            raise RuntimeError("Unable to start the local diagnostics server.") from self._error
        if self.port is None:
            raise RuntimeError("Diagnostics server did not report its listening port.")
        return self.port

    @staticmethod
    def _response(status: int, reason: str, headers: list[tuple[str, str]], body: bytes) -> Response:
        response_headers = Headers()
        for name, value in headers:
            response_headers[name] = value
        return Response(status, reason, response_headers, body)

    async def _process_request(self, connection: Any, request: Any) -> Response | None:
        expected_host = f"127.0.0.1:{self.port}"
        host = request.headers.get("Host", "")
        origin = request.headers.get("Origin")
        expected_origin = f"http://127.0.0.1:{self.port}"
        if host != expected_host or origin not in (None, expected_origin):
            body = b"Forbidden"
            return self._response(403, "Forbidden", [("Content-Length", str(len(body)))], body)
        if request.path == "/" or request.path.startswith("/?"):
            body = _PAGE.read_bytes()
            return self._response(200, "OK", [("Content-Type", "text/html; charset=utf-8"),
                                                ("Content-Length", str(len(body))),
                                                ("Cache-Control", "no-store")], body)
        if request.path != "/ws":
            body = b"Not found"
            return self._response(404, "Not Found", [("Content-Length", str(len(body)))], body)
        return None

    async def _client(self, connection: Any) -> None:
        if connection.request.path != "/ws":
            await connection.close(code=1008, reason="Use the /ws endpoint")
            return
        sequence = 0
        try:
            while True:
                batch = self.session.events_after(sequence)
                for event in batch:
                    await connection.send(json.dumps(event, ensure_ascii=False))
                    sequence = event["seq"]
                if self.session.is_finished and sequence >= self.session.last_sequence:
                    return
                await asyncio.sleep(0.025)
        except Exception:
            # A disconnected or slow client must never affect probe execution.
            return

    async def _serve(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._stop = asyncio.Event()
        async with serve(self._client, "127.0.0.1", 0, process_request=self._process_request,
                         max_size=None, ping_interval=20, ping_timeout=20) as server:
            sockets = server.sockets or []
            if not sockets:
                raise RuntimeError("Diagnostics server has no bound socket.")
            self.port = int(sockets[0].getsockname()[1])
            self._ready.set()
            await self._stop.wait()

    def _thread_main(self) -> None:
        try:
            asyncio.run(self._serve())
        except BaseException as exc:
            self._error = exc
            self._ready.set()

    def flush(self, timeout: float = 0.3) -> None:
        """Allow the event loop a bounded opportunity to send final queued events."""
        if self._thread.is_alive():
            # Delivery is asynchronous and best-effort; this bound cannot hold up the run.
            self._thread.join(timeout=max(0.0, min(timeout, 0.3)))

    def close(self, timeout: float = 0.5) -> None:
        loop, stop = self._loop, self._stop
        if loop is not None and stop is not None and loop.is_running():
            loop.call_soon_threadsafe(stop.set)
        if self._thread.is_alive() and threading.current_thread() is not self._thread:
            self._thread.join(timeout=max(0.0, timeout))
