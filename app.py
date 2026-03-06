#!/usr/bin/env python3
"""
gpu-pulse entry point.

Usage:
    python app.py [--host HOST] [--port PORT]

Defaults:
    host: 0.0.0.0
    port: 9400
"""

import argparse
from gpu_pulse import run_server


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="GPU Prometheus exporter (NVML-based)"
    )
    p.add_argument("--host", default="0.0.0.0", help="bind address")
    p.add_argument("--port", type=int, default=9400, help="listening port")
    p.add_argument(
        "--scrape-interval",
        type=float,
        default=15.0,
        metavar="SECONDS",
        help="suggested Prometheus scrape interval (informational)",
    )
    return p.parse_args()


if __name__ == "__main__":
    args = _parse_args()
    run_server(host=args.host, port=args.port, scrape_interval_s=args.scrape_interval)
