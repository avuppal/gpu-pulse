# gpu-pulse

**NVML-based GPU metrics exporter for Prometheus.**

Exposes per-GPU hardware counters on a `/metrics` HTTP endpoint using the
[Prometheus text exposition format](https://prometheus.io/docs/instrumenting/exposition_formats/).
No Prometheus client library dependency — just `pynvml` and the Python standard library.

---

## Metrics exposed

| Metric | Type | Description |
|--------|------|-------------|
| `gpu_sm_utilization_percent` | gauge | SM (shader/CUDA core) utilization 0–100 |
| `gpu_memory_used_bytes` | gauge | Device VRAM currently allocated |
| `gpu_memory_total_bytes` | gauge | Total device VRAM |
| `gpu_temperature_celsius` | gauge | On-die thermal sensor reading |
| `gpu_pcie_tx_bytes_total` | counter | Cumulative PCIe bytes transmitted (GPU → host/peer) |
| `gpu_pcie_rx_bytes_total` | counter | Cumulative PCIe bytes received (host/peer → GPU) |

All metrics carry `gpu_index` and `gpu_name` labels for multi-GPU nodes.

### Example output

```
# HELP gpu_sm_utilization_percent SM utilization as reported by NVML (0–100).
# TYPE gpu_sm_utilization_percent gauge
gpu_sm_utilization_percent{gpu_index="0",gpu_name="Tesla T4"} 78
gpu_sm_utilization_percent{gpu_index="1",gpu_name="Tesla T4"} 43

# HELP gpu_memory_used_bytes GPU device memory currently in use (bytes).
# TYPE gpu_memory_used_bytes gauge
gpu_memory_used_bytes{gpu_index="0",gpu_name="Tesla T4"} 8589934592

# HELP gpu_pcie_tx_bytes_total Cumulative PCIe bytes transmitted ...
# TYPE gpu_pcie_tx_bytes_total counter
gpu_pcie_tx_bytes_total{gpu_index="0",gpu_name="Tesla T4"} 1048576000
```

---

## Quick start

```bash
pip install pynvml
python app.py --port 9400
```

Then point Prometheus at `http://<host>:9400/metrics`.

### Prometheus scrape config

```yaml
scrape_configs:
  - job_name: gpu_exporter
    static_configs:
      - targets: ["<host>:9400"]
    scrape_interval: 15s
```

### Grafana

Import any NVIDIA GPU dashboard from grafana.com (e.g. ID **6387** or **14574**),
adjust the metric names to match the ones above, and you're live.

---

## Architecture

```
pynvml (NVIDIA Management Library)
    │
    ▼
gpu_pulse/nvml.py        — thin wrapper; easy to mock in tests
    │
    ▼
gpu_pulse/collector.py   — GPUCollector: snapshot → Prometheus text
    │
    ▼
gpu_pulse/server.py      — MetricsServer: stdlib HTTP server on /metrics
    │
    ▼
app.py                   — CLI entry point
```

The `gpu_pulse/nvml.py` abstraction layer is key: any code that uses
`GPUCollector(nvml_module=mock)` can run without CUDA hardware, making the
test suite runnable on any machine.

---

## Running the tests

No GPU or `pynvml` installation required:

```bash
pip install pytest
pytest tests/ -v
```

pynvml is stubbed in the test module header, so all 24 tests run on CPU-only
machines (CI, laptops, cloud VMs without GPU access).

---

## Why this matters for production AI infrastructure

- **Observability** is a first-class concern in any large-scale ML cluster.
  GPU utilization gaps are money left on the table — a machine paying $3/hr
  at 20% SM utilization is burning ~$2.40/hr.
- **PCIe bandwidth** counters expose data-staging bottlenecks: if `rx_bytes`
  grows fast but SM utilization is low, the GPU is waiting for host data.
- This exporter pattern (NVML → Prometheus → Grafana) is used by
  [DCGM-Exporter](https://github.com/NVIDIA/dcgm-exporter) (NVIDIA's
  production solution) and forms the foundation of GPU fleet monitoring at
  companies like Meta, Google, and OpenAI.
- Understanding how NVML works at this level — handles, utilization structs,
  memory info, PCIe throughput counters — is essential background for
  anyone working on ML infrastructure, capacity planning, or cost optimization.

---

## Requirements

- Python 3.10+
- `pynvml >= 11.0.0` (NVIDIA Management Library Python bindings)
- NVIDIA driver with NVML support (for runtime; not needed for tests)
