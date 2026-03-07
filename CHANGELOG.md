# Changelog

All notable changes to gpu-pulse are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).
Versions follow [Semantic Versioning](https://semver.org/).

---

## [Unreleased]

### Planned
- `gpu_power_draw_watts` and `gpu_power_limit_watts` gauges via
  `nvmlDeviceGetPowerUsage` / `nvmlDeviceGetPowerManagementLimit`.
- `gpu_fan_speed_percent` gauge via `nvmlDeviceGetFanSpeed`.
- `gpu_sm_clock_hz` and `gpu_memory_clock_hz` gauges for frequency throttle
  detection via `nvmlDeviceGetClockInfo`.
- `gpu_ecc_errors_corrected_total` and `gpu_ecc_errors_uncorrected_total`
  counters via `nvmlDeviceGetTotalEccErrors`.
- Prometheus alerting rule examples in `docs/alerts.yml`.
- Docker image published to `ghcr.io/avuppal/gpu-pulse`.

---

## [0.3.0] — 2025-02-01

### Added
- `docs/metrics.md`: full metric catalogue with NVML call references, driver
  version requirements, interpretation notes, and PromQL query examples.
- Prometheus alerting rule templates for temperature, VRAM, and idle GPU.

### Changed
- `MetricsServer` now sets `Content-Type: text/plain; version=0.0.4; charset=utf-8`
  on the `/metrics` response, fully complying with the Prometheus text
  exposition format spec.

### Fixed
- `GPUCollector.stop()` was raising `RuntimeError` if called twice (e.g., in a
  `finally` block after the collector was already stopped). Now idempotent.

---

## [0.2.0] — 2024-12-10

### Added
- PCIe bandwidth counters: `gpu_pcie_tx_bytes_total` and
  `gpu_pcie_rx_bytes_total` via `nvmlDeviceGetPcieThroughput`.
- Context manager support for `GPUCollector` (`__enter__` / `__exit__`).
- `GPUCollector(nvml_module=...)` constructor parameter — enables full mock
  injection for GPU-free unit testing.
- 24 unit tests in `tests/test_collector.py` using the mock NVML pattern;
  all tests pass without CUDA hardware.

### Changed
- `GPUInfo` NamedTuple extended with `pcie_tx_bytes` and `pcie_rx_bytes` fields.
- `README.md` updated with Prometheus scrape config and Grafana dashboard IDs.

---

## [0.1.0] — 2024-10-05

### Added
- Initial release of gpu-pulse.
- `gpu_pulse/nvml.py`: thin pynvml wrapper exposing `GPUInfo` NamedTuple,
  `init`, `shutdown`, `device_count`, and `collect_gpu`.
- `gpu_pulse/collector.py`: `GPUCollector` class rendering Prometheus text
  format from NVML snapshots. Supports gauge metrics: SM utilization,
  memory used/total, temperature.
- `gpu_pulse/server.py`: `MetricsServer` — stdlib-only HTTP server serving
  `/metrics` endpoint, no Prometheus client library dependency.
- `app.py`: CLI entry point with `--port` argument (default: 9400).
- `requirements.txt`: single runtime dependency (`pynvml>=11.0.0`).
- Example Prometheus scrape config and Grafana dashboard references in README.

---

## References

- [Prometheus Text Exposition Format](https://prometheus.io/docs/instrumenting/exposition_formats/)
- [NVML API Reference](https://docs.nvidia.com/deploy/nvml-api/)
- [pynvml Python Bindings](https://github.com/gpuopenanalytics/pynvml)
- [DCGM-Exporter (NVIDIA production solution)](https://github.com/NVIDIA/dcgm-exporter)
