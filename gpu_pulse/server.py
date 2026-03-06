"""
Minimal HTTP server that serves GPU Prometheus metrics on /metrics.

Uses only the Python standard library (http.server + socketserver) so there
are no additional web-framework dependencies.
"""

from __future__ import annotations

import http.server
import socketserver
import logging

from .collector import GPUCollector

logger = logging.getLogger(__name__)


class _MetricsHandler(http.server.BaseHTTPRequestHandler):
    """HTTP request handler; collector is injected via the server instance."""

    collector: GPUCollector  # set by MetricsServer.__init__

    def do_GET(self) -> None:  # noqa: N802
        if self.path not in ("/metrics", "/metrics/"):
            self._respond(404, "text/plain", b"Not Found\n")
            return
        try:
            body = self._server_ref.collector.render().encode("utf-8")
            self._respond(200, "text/plain; version=0.0.4; charset=utf-8", body)
        except Exception as exc:  # pragma: no cover
            logger.exception("error collecting metrics: %s", exc)
            self._respond(500, "text/plain", b"Internal Server Error\n")

    def _respond(self, code: int, content_type: str, body: bytes) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args) -> None:  # suppress default access log
        logger.debug("http: " + fmt, *args)

    @property
    def _server_ref(self) -> "MetricsServer":
        return self.server  # type: ignore[return-value]


class MetricsServer(socketserver.TCPServer):
    """TCP server that serves Prometheus metrics via HTTP.

    Parameters
    ----------
    host:
        Bind address.  Use ``"0.0.0.0"`` to listen on all interfaces.
    port:
        Listening port.  Prometheus convention is 9400–9499 for exporters.
    collector:
        A :class:`~gpu_pulse.collector.GPUCollector` instance.

    Examples
    --------
    >>> with GPUCollector() as c, MetricsServer("0.0.0.0", 9400, c) as srv:
    ...     srv.serve_forever()
    """

    allow_reuse_address = True

    def __init__(
        self,
        host: str,
        port: int,
        collector: GPUCollector,
    ) -> None:
        # Bind collector to handler class before super().__init__ so the
        # handler can reach it through self.server.collector.
        self.collector = collector
        super().__init__((host, port), _MetricsHandler)
        logger.info("metrics server listening on http://%s:%d/metrics", host, port)


def run_server(
    host: str = "0.0.0.0",
    port: int = 9400,
    scrape_interval_s: float = 15.0,
) -> None:
    """Start the GPU metrics server and block until interrupted.

    Parameters
    ----------
    host:
        Bind address.
    port:
        Listening port.
    scrape_interval_s:
        Informational only (Prometheus scrapes on its own schedule).
    """
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    with GPUCollector() as collector:
        with MetricsServer(host, port, collector) as server:
            logger.info(
                "gpu-pulse started — scrape http://%s:%d/metrics "
                "(suggested interval: %ss)",
                host,
                port,
                scrape_interval_s,
            )
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                logger.info("shutting down")
