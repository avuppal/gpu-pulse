"""
Thin wrapper around pynvml providing a stable interface for the collector.

Keeping pynvml calls behind this module makes unit-testing straightforward:
tests mock *this* module rather than reaching into pynvml directly.
"""

from __future__ import annotations

from typing import NamedTuple

import pynvml


class GPUInfo(NamedTuple):
    """All metrics for a single GPU at one point in time."""

    index: int
    name: str
    sm_utilization_pct: int     # 0–100
    memory_used_bytes: int      # bytes
    memory_total_bytes: int     # bytes
    temperature_celsius: int    # °C
    pcie_tx_bytes: int          # cumulative bytes transmitted on PCIe
    pcie_rx_bytes: int          # cumulative bytes received on PCIe


def init() -> None:
    """Initialize the NVML library.  Must be called before any other function."""
    pynvml.nvmlInit()


def shutdown() -> None:
    """Release NVML resources."""
    pynvml.nvmlShutdown()


def device_count() -> int:
    """Return the number of CUDA-capable GPUs in the system."""
    return pynvml.nvmlDeviceGetCount()


def collect_gpu(index: int) -> GPUInfo:
    """Return a :class:`GPUInfo` snapshot for the GPU at *index*.

    Parameters
    ----------
    index:
        Zero-based GPU index (0 … device_count()-1).

    Returns
    -------
    GPUInfo
        Current metrics snapshot.
    """
    handle = pynvml.nvmlDeviceGetHandleByIndex(index)

    name: str = pynvml.nvmlDeviceGetName(handle)
    if isinstance(name, bytes):
        name = name.decode("utf-8")

    util   = pynvml.nvmlDeviceGetUtilizationRates(handle)
    mem    = pynvml.nvmlDeviceGetMemoryInfo(handle)
    temp   = pynvml.nvmlDeviceGetTemperature(handle, pynvml.NVML_TEMPERATURE_GPU)

    # PCIe throughput counters (bytes since driver load)
    tx = pynvml.nvmlDeviceGetPcieThroughput(
        handle, pynvml.NVML_PCIE_UTIL_TX_BYTES
    )
    rx = pynvml.nvmlDeviceGetPcieThroughput(
        handle, pynvml.NVML_PCIE_UTIL_RX_BYTES
    )

    return GPUInfo(
        index=index,
        name=name,
        sm_utilization_pct=util.gpu,
        memory_used_bytes=mem.used,
        memory_total_bytes=mem.total,
        temperature_celsius=temp,
        pcie_tx_bytes=tx,
        pcie_rx_bytes=rx,
    )
