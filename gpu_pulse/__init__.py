"""
gpu-pulse — NVML-based GPU metrics exporter for Prometheus.

Exposes per-GPU metrics (SM utilization, memory, temperature, PCIe bandwidth)
on a /metrics HTTP endpoint in Prometheus text exposition format.

Public API
----------
GPUCollector   : collects raw metrics from all visible GPUs via pynvml
MetricsServer  : lightweight HTTP server that serializes metrics to /metrics
run_server     : convenience entry point
"""

from .collector import GPUCollector   # noqa: F401
from .server import MetricsServer, run_server  # noqa: F401
