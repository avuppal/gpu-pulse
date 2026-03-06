"""
GPUCollector — gathers metrics from all visible GPUs and serializes them
to Prometheus text exposition format (version 0.0.4).

Prometheus text format (simplified):
    # HELP <name> <description>
    # TYPE <name> gauge|counter|...
    <name>{<label>=<value>, ...} <numeric_value>

Reference: https://prometheus.io/docs/instrumenting/exposition_formats/
"""

from __future__ import annotations

from typing import Iterator

from . import nvml as _nvml


# ---------------------------------------------------------------------------
# Metric definitions (name, TYPE, help-string, value extractor)
# ---------------------------------------------------------------------------

_GAUGE_METRICS: list[tuple[str, str, object]] = [
    (
        "gpu_sm_utilization_percent",
        "SM utilization as reported by NVML (0–100).",
        lambda g: g.sm_utilization_pct,
    ),
    (
        "gpu_memory_used_bytes",
        "GPU device memory currently in use (bytes).",
        lambda g: g.memory_used_bytes,
    ),
    (
        "gpu_memory_total_bytes",
        "Total GPU device memory (bytes).",
        lambda g: g.memory_total_bytes,
    ),
    (
        "gpu_temperature_celsius",
        "GPU temperature reported by the on-die thermal sensor (°C).",
        lambda g: g.temperature_celsius,
    ),
]

_COUNTER_METRICS: list[tuple[str, str, object]] = [
    (
        "gpu_pcie_tx_bytes_total",
        "Cumulative PCIe bytes transmitted (GPU → host/peer) since driver load.",
        lambda g: g.pcie_tx_bytes,
    ),
    (
        "gpu_pcie_rx_bytes_total",
        "Cumulative PCIe bytes received (host/peer → GPU) since driver load.",
        lambda g: g.pcie_rx_bytes,
    ),
]


class GPUCollector:
    """Collects GPU metrics via NVML and renders them as Prometheus text.

    Parameters
    ----------
    nvml_module:
        Module that provides ``init``, ``shutdown``, ``device_count``, and
        ``collect_gpu``.  Defaults to the bundled :mod:`gpu_pulse.nvml`
        wrapper.  Swap for a mock in unit tests.

    Examples
    --------
    >>> collector = GPUCollector()
    >>> collector.start()
    >>> print(collector.render())
    >>> collector.stop()
    """

    def __init__(self, nvml_module=None) -> None:
        self._nvml = nvml_module if nvml_module is not None else _nvml
        self._started = False

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def start(self) -> None:
        """Initialize NVML.  Call once before :meth:`render`."""
        self._nvml.init()
        self._started = True

    def stop(self) -> None:
        """Shut down NVML and release resources."""
        if self._started:
            self._nvml.shutdown()
            self._started = False

    def __enter__(self) -> "GPUCollector":
        self.start()
        return self

    def __exit__(self, *_exc) -> None:
        self.stop()

    # ------------------------------------------------------------------
    # Snapshot
    # ------------------------------------------------------------------

    def snapshot(self) -> list[_nvml.GPUInfo]:
        """Return a fresh :class:`~gpu_pulse.nvml.GPUInfo` list for all GPUs."""
        if not self._started:
            raise RuntimeError("call start() before snapshot()")
        n = self._nvml.device_count()
        return [self._nvml.collect_gpu(i) for i in range(n)]

    # ------------------------------------------------------------------
    # Prometheus text rendering
    # ------------------------------------------------------------------

    def render(self) -> str:
        """Serialize current GPU metrics to Prometheus text exposition format.

        Returns
        -------
        str
            UTF-8 text body ready to be served as the ``/metrics`` response.
        """
        gpus = self.snapshot()
        lines: list[str] = []

        for name, help_text, extractor in _GAUGE_METRICS:
            lines += list(_emit_metric(name, "gauge", help_text, extractor, gpus))

        for name, help_text, extractor in _COUNTER_METRICS:
            lines += list(_emit_metric(name, "counter", help_text, extractor, gpus))

        lines.append("")  # trailing newline
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _emit_metric(
    name: str,
    metric_type: str,
    help_text: str,
    extractor,
    gpus: list[_nvml.GPUInfo],
) -> Iterator[str]:
    """Yield Prometheus text lines for one metric across all GPUs."""
    yield f"# HELP {name} {help_text}"
    yield f"# TYPE {name} {metric_type}"
    for gpu in gpus:
        label = f'gpu_index="{gpu.index}",gpu_name="{gpu.name}"'
        value = extractor(gpu)
        yield f"{name}{{{label}}} {value}"
