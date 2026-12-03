"""Zero-dependency localhost HTTP server for the research dashboard.

Only the Python standard library serves requests: ``ThreadingHTTPServer`` keeps a
polling browser from blocking a long backtest lookup, and every JSON response is
strictly serialised (non-finite floats become ``null``) so a half-written metric
can never break the page. The server is read-only and binds to loopback by
default; it is a window into the registry, not an API with write access.
"""

from __future__ import annotations

import json
import math
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from ..config import get_project_root
from .api import DashboardDataProvider

__all__ = ["DashboardServer", "create_server", "serve_dashboard"]

_UI_PATH = Path(__file__).with_name("ui.html")
_LOCAL_ORIGIN_HOSTS = {"localhost", "127.0.0.1", "::1"}


def _sanitize(payload: Any) -> Any:
    if payload is None or isinstance(payload, (str, bool, int)):
        return payload
    if isinstance(payload, float):
        return payload if math.isfinite(payload) else None
    if isinstance(payload, dict):
        return {str(key): _sanitize(value) for key, value in payload.items()}
    if isinstance(payload, (list, tuple, set)):
        return [_sanitize(value) for value in payload]
    return str(payload)


def _int_param(query: dict[str, list[str]], name: str, default: int, *, low: int, high: int) -> int:
    values = query.get(name)
    if not values:
        return default
    try:
        value = int(values[-1])
    except (TypeError, ValueError):
        return default
    return max(low, min(high, value))


def _first_param(query: dict[str, list[str]], name: str) -> str | None:
    values = query.get(name)
    if not values:
        return None
    value = values[-1].strip()
    return value or None


def _bool_param(query: dict[str, list[str]], name: str, default: bool) -> bool:
    values = query.get(name)
    if not values:
        return default
    value = values[-1].strip().lower()
    if not value:
        return default
    return value not in {"0", "false", "no", "off"}


class DashboardServer(ThreadingHTTPServer):
    """Threaded loopback server carrying one data provider."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        provider: DashboardDataProvider,
    ) -> None:
        self.provider = provider
        super().__init__(server_address, _DashboardHandler)


class _DashboardHandler(BaseHTTPRequestHandler):
    server_version = "stratminer-dashboard/1.0"
    sys_version = ""

    # -- plumbing ----------------------------------------------------------
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        """Stay quiet: the browser polls the API every few seconds."""

    def _cors_headers(self) -> None:
        origin = self.headers.get("Origin")
        if not origin:
            return
        try:
            host = urlsplit(origin).hostname
        except ValueError:
            return
        if host in _LOCAL_ORIGIN_HOSTS:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")

    def _send_bytes(
        self,
        body: bytes,
        content_type: str,
        status: int = HTTPStatus.OK,
    ) -> None:
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self._cors_headers()
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            # The browser navigated away mid-response; nothing to recover.
            return

    def _send_json(self, payload: Any, status: int = HTTPStatus.OK) -> None:
        try:
            body = json.dumps(
                _sanitize(payload),
                ensure_ascii=False,
                allow_nan=False,
                separators=(",", ":"),
            ).encode("utf-8")
        except (TypeError, ValueError):
            body = b'{"error":"unserialisable payload"}'
            status = HTTPStatus.INTERNAL_SERVER_ERROR
        self._send_bytes(body, "application/json; charset=utf-8", status)

    def _send_error_json(self, status: int, message: str) -> None:
        self._send_json({"error": message, "status": int(status)}, status)

    def _send_html(self) -> None:
        try:
            body = _UI_PATH.read_bytes()
        except OSError:
            self._send_error_json(HTTPStatus.INTERNAL_SERVER_ERROR, "dashboard UI asset is missing")
            return
        self._send_bytes(body, "text/html; charset=utf-8")

    # -- routes ------------------------------------------------------------
    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(HTTPStatus.NO_CONTENT)
        self.send_header("Allow", "GET, HEAD, OPTIONS")
        self.send_header("Access-Control-Allow-Methods", "GET, HEAD, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self._cors_headers()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_HEAD(self) -> None:  # noqa: N802
        self._route()

    def do_GET(self) -> None:  # noqa: N802
        self._route()

    def _provider_for(self, query: dict[str, list[str]]) -> DashboardDataProvider:
        base: DashboardDataProvider = self.server.provider  # type: ignore[attr-defined]
        requested = _first_param(query, "experiment")
        if requested and requested != base.experiment_id:
            return DashboardDataProvider(base.project_root, requested, base.opencode_db_path)
        return base

    def _route(self) -> None:
        parsed = urlsplit(self.path)
        path = unquote(parsed.path)
        query = parse_qs(parsed.query)
        provider: DashboardDataProvider = self.server.provider  # type: ignore[attr-defined]

        try:
            if path in {"/", "/index.html"}:
                self._send_html()
                return
            if path == "/favicon.ico":
                self._send_bytes(b"", "image/x-icon", HTTPStatus.NO_CONTENT)
                return
            if path == "/api/health":
                self._send_json({"ok": True})
                return
            if path == "/api/experiments":
                self._send_json(provider.list_experiments())
                return
            scoped = self._provider_for(query)
            if path == "/api/overview":
                self._send_json(scoped.get_overview())
                return
            if path == "/api/trials":
                self._send_json(
                    scoped.get_trials(
                        island=_first_param(query, "island"),
                        agent=_first_param(query, "agent"),
                    )
                )
                return
            if path == "/api/curves":
                limit = _int_param(query, "limit", 8, low=1, high=40)
                self._send_json(
                    scoped.get_equity_curves(
                        island=_first_param(query, "island"),
                        limit=limit,
                        include_benchmark=_bool_param(query, "benchmark", True),
                    )
                )
                return
            if path == "/api/agent-stream":
                limit = _int_param(query, "limit", 60, low=1, high=200)
                self._send_json(
                    scoped.get_agent_stream(
                        island=_first_param(query, "island"),
                        agent=_first_param(query, "agent"),
                        limit=limit,
                    )
                )
                return
            if path == "/api/feed":
                limit = _int_param(query, "limit", 40, low=1, high=200)
                self._send_json(
                    scoped.get_activity_feed(
                        island=_first_param(query, "island"),
                        limit=limit,
                    )
                )
                return
            if path == "/api/feedback":
                limit = _int_param(query, "limit", 50, low=1, high=500)
                self._send_json(
                    scoped.get_feedback(
                        island=_first_param(query, "island"),
                        agent=_first_param(query, "agent"),
                        limit=limit,
                    )
                )
                return
            if path.startswith("/api/trial/"):
                trial_id = path[len("/api/trial/") :].strip("/")
                if not trial_id:
                    self._send_error_json(HTTPStatus.BAD_REQUEST, "trial id is required")
                    return
                detail = scoped.get_trial_detail(trial_id)
                if detail is None:
                    self._send_error_json(HTTPStatus.NOT_FOUND, f"unknown trial: {trial_id}")
                    return
                self._send_json(detail)
                return
            if path.startswith("/api/"):
                self._send_error_json(HTTPStatus.NOT_FOUND, f"unknown endpoint: {path}")
                return
            self._send_error_json(HTTPStatus.NOT_FOUND, "not found")
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception as exc:  # keep the server alive if one read hiccups
            self._send_error_json(
                HTTPStatus.INTERNAL_SERVER_ERROR, f"internal error: {type(exc).__name__}"
            )


def create_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    *,
    project_root: Path | None = None,
    experiment_id: str | None = None,
) -> ThreadingHTTPServer:
    """Create (but do not start) a configured dashboard server.

    Pass ``port=0`` to let the OS pick a free port; the bound port is available as
    ``server.server_address[1]``.
    """

    root = Path(project_root) if project_root is not None else get_project_root()
    provider = DashboardDataProvider(root, experiment_id)
    return DashboardServer((host, int(port)), provider)


def serve_dashboard(
    host: str = "127.0.0.1",
    port: int = 8765,
    *,
    project_root: Path | None = None,
    experiment_id: str | None = None,
) -> None:
    """Serve the dashboard until Ctrl-C, printing the URL to open."""

    server = create_server(host, port, project_root=project_root, experiment_id=experiment_id)
    bound_host, bound_port = server.server_address[:2]
    display_host = "127.0.0.1" if bound_host in {"0.0.0.0", "::"} else bound_host
    provider: DashboardDataProvider = server.provider  # type: ignore[attr-defined]
    print(
        f"stratminer dashboard — experiment {provider.experiment_id}\n"
        f"  http://{display_host}:{bound_port}\n"
        "  Ctrl-C to stop"
    )
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print("\nstopping dashboard…")
    finally:
        server.shutdown()
        server.server_close()
