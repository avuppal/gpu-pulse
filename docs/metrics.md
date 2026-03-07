# gpu-pulse Metrics Reference

Complete catalogue of every metric exported by gpu-pulse, including Prometheus
type, labels, description, collection mechanism, and example PromQL queries.

---

## Label Glossary

Every metric carries the following labels on every sample:

| Label | Type | Example | Description |
|-------|------|---------|-------------|
| `gpu_index` | string (integer) | `"0"` | Zero-based GPU ordinal as reported by NVML |
| `gpu_name` | string | `"Tesla T4"` | GPU product name from `nvmlDeviceGetName` |

All labels are low-cardinality. Do **not** add process-level or request-level
labels — these would create unbounded time-series growth in your TSDB.

---

## Metric Definitions

### `gpu_sm_utilization_percent`

| Attribute | Value |
|-----------|-------|
| **Type** | Gauge |
| **Unit** | Percent (0–100) |
| **NVML call** | `nvmlDeviceGetUtilizationRates(handle).gpu` |
| **Min driver** | R304 |
| **Scrape cost** | Negligible |

**Description:**  
Percentage of the last sample window (typically 1/6 second) during which at
least one warp was active on any SM (Streaming Multiprocessor). This is the
primary signal for GPU compute utilization.

> **Interpretation note:** SM utilization measures *occupancy*, not *efficiency*.
> A kernel can show 100% SM utilization while achieving only 20% of theoretical
> FLOP/s if it is memory-bandwidth-bound. Correlate with
> `gpu_memory_used_bytes` growth and PCIe counters for the full picture.

**Example PromQL:**

```promql
# Current utilization per GPU
gpu_sm_utilization_percent

# Average utilization across all GPUs on a node
avg by (instance) (gpu_sm_utilization_percent)

# Alert: any GPU below 30% for 10 minutes (underutilization / idle billing)
gpu_sm_utilization_percent < 30

# p95 utilization over the last hour (rolling window)
quantile_over_time(0.95, gpu_sm_utilization_percent[1h])
```

---

### `gpu_memory_used_bytes`

| Attribute | Value |
|-----------|-------|
| **Type** | Gauge |
| **Unit** | Bytes |
| **NVML call** | `nvmlDeviceGetMemoryInfo(handle).used` |
| **Min driver** | R304 |
| **Scrape cost** | Negligible |

**Description:**  
Total device VRAM currently allocated across all processes using this GPU.
Includes model weights, KV cache, activation buffers, and framework overhead.
This is the single most important metric for multi-model serving and OOM
prevention.

**Example PromQL:**

```promql
# Memory used in GB
gpu_memory_used_bytes / 1e9

# Memory utilization ratio (0–1)
gpu_memory_used_bytes / gpu_memory_total_bytes

# Alert: VRAM > 90% full
(gpu_memory_used_bytes / gpu_memory_total_bytes) > 0.90

# Free VRAM available for new allocations
gpu_memory_total_bytes - gpu_memory_used_bytes

# Memory used by GPU 0 over the last 30 minutes
gpu_memory_used_bytes{gpu_index="0"}[30m]
```

---

### `gpu_memory_total_bytes`

| Attribute | Value |
|-----------|-------|
| **Type** | Gauge |
| **Unit** | Bytes |
| **NVML call** | `nvmlDeviceGetMemoryInfo(handle).total` |
| **Min driver** | R304 |
| **Scrape cost** | Negligible |

**Description:**  
Total physical VRAM capacity of the GPU. This value is fixed for the lifetime
of the process (it does not change at runtime). Reported as a gauge rather than
a constant to allow Prometheus to track hardware inventory changes (e.g.,
node replacement with a different GPU SKU).

> For A100 SXM4 80 GB: `85,899,345,920` bytes  
> For Tesla T4 16 GB: `17,179,869,184` bytes  
> For H100 SXM5 80 GB: `85,899,345,920` bytes

**Example PromQL:**

```promql
# Total VRAM in GB per GPU (useful in Grafana stat panels)
gpu_memory_total_bytes / 1e9

# Identify which nodes have A100 80GB vs T4 16GB
gpu_memory_total_bytes > 80e9   # A100/H100 80GB nodes
gpu_memory_total_bytes < 20e9   # T4 16GB nodes
```

---

### `gpu_temperature_celsius`

| Attribute | Value |
|-----------|-------|
| **Type** | Gauge |
| **Unit** | Degrees Celsius (°C) |
| **NVML call** | `nvmlDeviceGetTemperature(handle, NVML_TEMPERATURE_GPU)` |
| **Min driver** | R304 |
| **Scrape cost** | Negligible |

**Description:**  
On-die thermal sensor reading for the GPU core. NVML returns the temperature
from the primary thermal diode. This is the value NVIDIA's driver uses for
thermal throttling decisions.

> **Typical operating ranges:**
> - Normal load: 65–80 °C
> - Thermal throttle threshold: ~83–87 °C (GPU-dependent)
> - Shutdown threshold: ~90–95 °C

**Example PromQL:**

```promql
# Current temperature per GPU
gpu_temperature_celsius

# Alert: temperature approaching throttle threshold
gpu_temperature_celsius > 85

# Maximum temperature seen in the last 1 hour
max_over_time(gpu_temperature_celsius[1h])

# Rate of temperature rise (°C/min) — catch runaway thermals
rate(gpu_temperature_celsius[5m]) * 60
```

---

### `gpu_pcie_tx_bytes_total`

| Attribute | Value |
|-----------|-------|
| **Type** | Counter |
| **Unit** | Bytes |
| **NVML call** | `nvmlDeviceGetPcieThroughput(handle, NVML_PCIE_UTIL_TX_BYTES)` |
| **Min driver** | R340 |
| **Scrape cost** | Low (one MMIO read per GPU) |
| **Reset behavior** | Resets on driver reload |

**Description:**  
Cumulative bytes transmitted from the GPU to the host CPU or a peer GPU over
the PCIe bus since the driver was loaded. Useful for diagnosing data-staging
bottlenecks: if `tx_bytes` grows rapidly but SM utilization is low, the GPU
may be spending time copying results back to host memory faster than it can
consume new work.

> **Note:** `nvmlDeviceGetPcieThroughput` actually returns an instantaneous
> throughput sample in KB/s (not cumulative bytes). gpu-pulse accumulates this
> into a counter by summing at each scrape interval. Treat this counter as an
> approximation — it is not monotonically guaranteed across driver reloads.

**Example PromQL:**

```promql
# PCIe TX throughput in MB/s (rate over 1-minute window)
rate(gpu_pcie_tx_bytes_total[1m]) / 1e6

# PCIe TX vs RX ratio — asymmetric traffic indicates output-heavy workloads
rate(gpu_pcie_tx_bytes_total[5m]) / rate(gpu_pcie_rx_bytes_total[5m])

# Total bytes transmitted since last scrape (delta)
increase(gpu_pcie_tx_bytes_total[1m])

# Alert: sustained PCIe TX > 10 GB/s (near PCIe 4.0 x16 limit of ~31 GB/s)
rate(gpu_pcie_tx_bytes_total[1m]) > 10e9
```

---

### `gpu_pcie_rx_bytes_total`

| Attribute | Value |
|-----------|-------|
| **Type** | Counter |
| **Unit** | Bytes |
| **NVML call** | `nvmlDeviceGetPcieThroughput(handle, NVML_PCIE_UTIL_RX_BYTES)` |
| **Min driver** | R340 |
| **Scrape cost** | Low |
| **Reset behavior** | Resets on driver reload |

**Description:**  
Cumulative bytes received by the GPU from the host CPU or peer GPU over PCIe.
High RX bandwidth relative to SM utilization indicates the GPU is
data-staging-bound: you're shipping data to the GPU faster than it can process
it, or the GPU is frequently idle waiting for the next batch.

**Example PromQL:**

```promql
# PCIe RX throughput in MB/s
rate(gpu_pcie_rx_bytes_total[1m]) / 1e6

# Total PCIe bidirectional bandwidth
(rate(gpu_pcie_tx_bytes_total[1m]) + rate(gpu_pcie_rx_bytes_total[1m])) / 1e6

# Detect staging bottleneck: high RX, low SM utilization
(rate(gpu_pcie_rx_bytes_total[5m]) / 1e6 > 5000)
  and (gpu_sm_utilization_percent < 40)

# Alert: combined PCIe bandwidth exceeds 25 GB/s (PCIe Gen 4 x16 saturation)
(rate(gpu_pcie_tx_bytes_total[1m]) + rate(gpu_pcie_rx_bytes_total[1m])) > 25e9
```

---

## Derived Metrics and Dashboard Recipes

These are not exported directly but can be computed in Prometheus or Grafana:

### Memory utilization (ratio)

```promql
gpu_memory_used_bytes / gpu_memory_total_bytes
```

### Free VRAM

```promql
(gpu_memory_total_bytes - gpu_memory_used_bytes) / 1e9
```

### PCIe total bandwidth (bidirectional)

```promql
(
  rate(gpu_pcie_tx_bytes_total[1m])
  + rate(gpu_pcie_rx_bytes_total[1m])
) / 1e6  # MB/s
```

### GPU efficiency proxy (utilization per GB used)

```promql
gpu_sm_utilization_percent / (gpu_memory_used_bytes / 1e9)
```

### Fleet-wide average utilization

```promql
avg(gpu_sm_utilization_percent)
```

### GPU cost waste signal (low utilization, running)

```promql
# Percentage of GPU-hours wasted at <20% utilization in the last hour
(
  count_over_time(gpu_sm_utilization_percent < 20 [1h])
  / count_over_time(gpu_sm_utilization_percent[1h])
) * 100
```

---

## Grafana Dashboard Integration

Import a community NVIDIA GPU dashboard (e.g. Grafana ID **6387** or **14574**)
and remap metric names using the Grafana panel variable substitution. Key
panels to configure:

| Panel | Metric | Visualization |
|-------|--------|---------------|
| SM Utilization | `gpu_sm_utilization_percent` | Time series, threshold at 80% |
| VRAM Usage | `gpu_memory_used_bytes / gpu_memory_total_bytes` | Gauge, 0–100% |
| Temperature | `gpu_temperature_celsius` | Time series, threshold at 85°C |
| PCIe Bandwidth | `rate(gpu_pcie_{tx,rx}_bytes_total[1m])/1e6` | Time series, fill |
| GPU Count | `count(gpu_sm_utilization_percent)` | Stat panel |

---

## Prometheus Alerting Rules

Recommended `alerts.yml` to accompany this exporter:

```yaml
groups:
  - name: gpu_pulse
    rules:
      - alert: GPUHighTemperature
        expr: gpu_temperature_celsius > 85
        for: 2m
        labels:
          severity: warning
        annotations:
          summary: "GPU {{ $labels.gpu_index }} on {{ $labels.instance }} overheating"
          description: "Temperature {{ $value }}°C exceeds 85°C threshold"

      - alert: GPUMemoryFull
        expr: (gpu_memory_used_bytes / gpu_memory_total_bytes) > 0.95
        for: 1m
        labels:
          severity: critical
        annotations:
          summary: "GPU {{ $labels.gpu_index }} VRAM > 95% full"
          description: "OOM risk: {{ $value | humanizePercentage }} of VRAM used"

      - alert: GPUUnderutilized
        expr: gpu_sm_utilization_percent < 10
        for: 15m
        labels:
          severity: info
        annotations:
          summary: "GPU {{ $labels.gpu_index }} idle for 15+ minutes"
          description: "SM utilization {{ $value }}% — potential wasted spend"
```

---

## Minimum NVML / Driver Version Matrix

| Metric | Min NVML | Min Driver |
|--------|----------|------------|
| `gpu_sm_utilization_percent` | 5.x | R304 |
| `gpu_memory_used_bytes` | 5.x | R304 |
| `gpu_memory_total_bytes` | 5.x | R304 |
| `gpu_temperature_celsius` | 5.x | R304 |
| `gpu_pcie_tx_bytes_total` | 6.x | R340 |
| `gpu_pcie_rx_bytes_total` | 6.x | R340 |

All metrics are available on consumer (GeForce), professional (Quadro/RTX),
and data-center (Tesla/A100/H100) GPU families with the appropriate driver.
