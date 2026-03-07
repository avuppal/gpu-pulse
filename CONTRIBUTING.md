# Contributing to gpu-pulse

gpu-pulse is a lightweight NVML-to-Prometheus bridge. Contributions are
welcome in three areas: **new NVML metrics**, **Prometheus collector logic**,
and **test infrastructure**. This guide covers all three in depth.

---

## Table of Contents

1. [Development Setup](#development-setup)
2. [Project Layout](#project-layout)
3. [Adding a New NVML Metric](#adding-a-new-nvml-metric)
4. [Writing a Prometheus Collector](#writing-a-prometheus-collector)
5. [Mock Testing Pattern](#mock-testing-pattern)
6. [Naming Conventions](#naming-conventions)
7. [Pull Request Checklist](#pull-request-checklist)

---

## Development Setup

```bash
git clone https://github.com/avuppal/gpu-pulse.git
cd gpu-pulse

# No GPU required for development and testing
pip install pytest

# Runtime (only needed to run against real NVIDIA hardware)
pip install pynvml>=11.0.0
```

Run the full test suite (24 tests, no GPU required):

```bash
pytest tests/ -v
```

---

## Project Layout

```
gpu_pulse/
  __init__.py      # Package entry; exports GPUCollector, MetricsServer
  nvml.py          # Thin pynvml wrapper: GPUInfo NamedTuple + init/shutdown/collect_gpu
  collector.py     # GPUCollector: calls nvml.py, renders Prometheus text
  server.py        # MetricsServer: stdlib HTTP server, serves /metrics
app.py             # CLI entry point (--port flag)
tests/
  test_collector.py  # Unit tests using mock nvml module
docs/
  metrics.md         # Metric catalogue with PromQL examples
```

**The critical architecture decision:** `gpu_pulse/nvml.py` is the only file
that ever imports `pynvml`. Everything else depends on the interface defined by
`GPUInfo` and the four functions (`init`, `shutdown`, `device_count`,
`collect_gpu`). This seam is what makes GPU-free testing possible.

---

## Adding a New NVML Metric

### Step 1 — Find the pynvml call

Check the [NVML API reference](https://docs.nvidia.com/deploy/nvml-api/) and
the [pynvml Python bindings](https://github.com/gpuopenanalytics/pynvml) to
find the appropriate call. Common patterns:

```python
# Temperature (NVML_TEMPERATURE_GPU = on-die sensor)
pynvml.nvmlDeviceGetTemperature(handle, pynvml.NVML_TEMPERATURE_GPU)

# Fan speed (0–100%)
pynvml.nvmlDeviceGetFanSpeed(handle)

# Power draw (milliwatts → divide by 1000 for watts)
pynvml.nvmlDeviceGetPowerUsage(handle)  # returns mW

# Power cap (TDP limit in milliwatts)
pynvml.nvmlDeviceGetPowerManagementLimit(handle)

# ECC errors (corrected / uncorrected)
pynvml.nvmlDeviceGetTotalEccErrors(
    handle,
    pynvml.NVML_MEMORY_ERROR_TYPE_CORRECTED,
    pynvml.NVML_VOLATILE_ECC,
)

# Clock speeds (MHz)
pynvml.nvmlDeviceGetClockInfo(handle, pynvml.NVML_CLOCK_SM)   # SM clock
pynvml.nvmlDeviceGetClockInfo(handle, pynvml.NVML_CLOCK_MEM)  # Memory clock
```

### Step 2 — Add the field to `GPUInfo`

`gpu_pulse/nvml.py` defines the `GPUInfo` NamedTuple. Add your new field:

```python
class GPUInfo(NamedTuple):
    index: int
    name: str
    sm_utilization_pct: int
    memory_used_bytes: int
    memory_total_bytes: int
    temperature_celsius: int
    pcie_tx_bytes: int
    pcie_rx_bytes: int
    # ADD HERE — keep alphabetical within each category
    power_draw_watts: float        # new
    power_limit_watts: float       # new
```

Then populate it in `collect_gpu`:

```python
def collect_gpu(index: int) -> GPUInfo:
    handle = pynvml.nvmlDeviceGetHandleByIndex(index)
    # ... existing calls ...
    power_mw   = pynvml.nvmlDeviceGetPowerUsage(handle)
    power_lim  = pynvml.nvmlDeviceGetPowerManagementLimit(handle)

    return GPUInfo(
        # ... existing fields ...
        power_draw_watts=power_mw / 1000.0,
        power_limit_watts=power_lim / 1000.0,
    )
```

> **Note:** Some NVML calls are not available on all GPU SKUs or driver versions.
> Wrap optional calls in a `try/except pynvml.NVMLError` and return a sentinel
> value (e.g. `-1` or `float('nan')`) so the exporter doesn't crash on older
> hardware. Document the minimum driver version in `docs/metrics.md`.

### Step 3 — Register the metric in `collector.py`

`gpu_pulse/collector.py` contains two lists: `_GAUGE_METRICS` and
`_COUNTER_METRICS`. Add your metric to the appropriate list:

```python
_GAUGE_METRICS: list[tuple[str, str, object]] = [
    # ... existing gauges ...
    (
        "gpu_power_draw_watts",
        "GPU board power draw as reported by NVML (watts).",
        lambda g: g.power_draw_watts,
    ),
    (
        "gpu_power_limit_watts",
        "GPU power management limit (TDP cap) in watts.",
        lambda g: g.power_limit_watts,
    ),
]
```

**Gauge vs Counter:**
- **Gauge**: current state that can go up or down (utilization, temperature,
  memory used, fan speed, clock speed, power).
- **Counter**: monotonically increasing total (PCIe bytes, ECC error counts,
  retired pages). Counter names must end in `_total`.

### Step 4 — Update `docs/metrics.md`

Add a row to the metrics catalogue (see `docs/metrics.md` for format).

---

## Writing a Prometheus Collector

The `_emit_metric` helper in `collector.py` handles the standard
`# HELP / # TYPE / <name>{labels} <value>` output format. You should not
need to modify it unless you are adding a new **metric type** (e.g., histograms).

### Adding a histogram (advanced)

NVML doesn't natively expose histogram data, but if you add a layer that
buckets observations (e.g., binned latency from a custom monitoring hook),
you'll need to extend the renderer:

```python
def _emit_histogram(
    name: str,
    help_text: str,
    buckets: list[float],   # upper bounds, e.g. [10, 25, 50, 100, 250, +Inf]
    counts: list[int],
    total_sum: float,
    labels: str,
) -> Iterator[str]:
    yield f"# HELP {name} {help_text}"
    yield f"# TYPE {name} histogram"
    cumulative = 0
    for le, count in zip(buckets, counts):
        cumulative += count
        le_str = "+Inf" if le == float("inf") else str(le)
        yield f'{name}_bucket{{{labels},le="{le_str}"}} {cumulative}'
    yield f"{name}_sum{{{labels}}} {total_sum}"
    yield f"{name}_count{{{labels}}} {cumulative}"
```

### Label cardinality

Keep label cardinality low. `gpu_index` and `gpu_name` are fine — a node has
≤8 GPUs in typical deployments. Do **not** add labels that vary per-sample
(e.g., process PID, kernel name) — this creates unbounded time series in
Prometheus and will OOM your TSDB.

---

## Mock Testing Pattern

gpu-pulse tests run without any GPU hardware by swapping the real `nvml` module
for a lightweight mock. The mock is defined inline in the test file.

### How the mock works

```python
# tests/test_collector.py

import types, pytest
from gpu_pulse.collector import GPUCollector
from gpu_pulse.nvml import GPUInfo

# 1. Build a minimal mock module that matches the gpu_pulse.nvml interface
mock_nvml = types.SimpleNamespace(
    init=lambda: None,
    shutdown=lambda: None,
    device_count=lambda: 2,
    collect_gpu=lambda i: GPUInfo(
        index=i,
        name=f"MockGPU-{i}",
        sm_utilization_pct=50 + i * 10,
        memory_used_bytes=4 * 1024**3,
        memory_total_bytes=40 * 1024**3,
        temperature_celsius=65,
        pcie_tx_bytes=1_000_000 * (i + 1),
        pcie_rx_bytes=500_000 * (i + 1),
    ),
)

# 2. Inject the mock into GPUCollector via constructor
@pytest.fixture
def collector():
    c = GPUCollector(nvml_module=mock_nvml)
    c.start()
    yield c
    c.stop()

# 3. Write assertions against rendered Prometheus text
def test_sm_utilization_present(collector):
    text = collector.render()
    assert 'gpu_sm_utilization_percent{gpu_index="0"' in text
    assert 'gpu_sm_utilization_percent{gpu_index="1"' in text

def test_counter_names_end_in_total(collector):
    text = collector.render()
    assert "gpu_pcie_tx_bytes_total" in text
    assert "gpu_pcie_rx_bytes_total" in text
```

### Adding mock coverage for a new metric

When you add a new field to `GPUInfo`, update the mock's `collect_gpu` lambda
to include a realistic value for that field. Tests should assert:

1. The metric name appears in `collector.render()` output.
2. The numeric value is what you put in the mock.
3. Both `# HELP` and `# TYPE` lines precede the sample lines.
4. Labels are correct: `gpu_index` and `gpu_name` present.

```python
def test_power_draw_metric(collector):
    text = collector.render()
    assert "# HELP gpu_power_draw_watts" in text
    assert "# TYPE gpu_power_draw_watts gauge" in text
    assert 'gpu_power_draw_watts{gpu_index="0",gpu_name="MockGPU-0"} 250.0' in text
```

### Testing error paths

Test that the server returns `200 OK` with `Content-Type: text/plain`:

```python
from gpu_pulse.server import MetricsServer
import urllib.request, threading

def test_server_returns_200(collector):
    server = MetricsServer(port=19400, collector=collector)
    t = threading.Thread(target=server.serve_once, daemon=True)
    t.start()
    resp = urllib.request.urlopen("http://localhost:19400/metrics", timeout=2)
    assert resp.status == 200
    assert "text/plain" in resp.headers["Content-Type"]
```

---

## Naming Conventions

Follow the
[Prometheus metric naming best practices](https://prometheus.io/docs/practices/naming/):

| Rule | Example |
|------|---------|
| Prefix with the exporter name | `gpu_` |
| Use `_bytes`, `_seconds`, `_celsius`, `_percent` suffixes | `gpu_temperature_celsius` |
| Counters end in `_total` | `gpu_pcie_tx_bytes_total` |
| No camelCase; use `_` separators | `gpu_sm_utilization_percent` (not `gpuSmUtilizationPercent`) |
| Labels in `snake_case` | `gpu_index`, `gpu_name` |
| Never encode units in label values | `gpu_clock_hz`, not `gpu_clock{unit="hz"}` |

---

## Pull Request Checklist

- [ ] New NVML call documented with minimum driver version in `docs/metrics.md`
- [ ] `GPUInfo` NamedTuple updated with new field
- [ ] `collect_gpu` populates the field (with graceful fallback for unsupported SKUs)
- [ ] `collector.py` metric list updated with correct type (gauge vs counter)
- [ ] Mock in `tests/` updated to include new field
- [ ] New tests assert `# HELP`, `# TYPE`, sample line, and label presence
- [ ] `pytest tests/ -v` passes (all tests, no GPU required)
- [ ] `docs/metrics.md` row added
- [ ] `CHANGELOG.md` updated under `[Unreleased]`
