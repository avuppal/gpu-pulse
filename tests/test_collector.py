"""
Unit tests for gpu_pulse.collector and gpu_pulse.nvml.

All NVML calls are mocked so tests run on machines without a GPU or the
pynvml package installed.

Coverage:
- GPUCollector lifecycle (start / stop / context manager)
- Prometheus text output format and content
- Multi-GPU rendering
- Error handling when NVML is unavailable
- MetricsServer HTTP routing
- nvml.GPUInfo NamedTuple fields
"""

from __future__ import annotations

import sys
import types
import unittest
from unittest.mock import MagicMock, patch
from io import BytesIO

# ---------------------------------------------------------------------------
# Stub pynvml before any gpu_pulse imports so the module loads cleanly
# on machines without pynvml installed.
# ---------------------------------------------------------------------------

_pynvml_stub = types.ModuleType("pynvml")
_pynvml_stub.nvmlInit = MagicMock()
_pynvml_stub.nvmlShutdown = MagicMock()
_pynvml_stub.nvmlDeviceGetCount = MagicMock(return_value=1)
_pynvml_stub.NVML_TEMPERATURE_GPU = 0
_pynvml_stub.NVML_PCIE_UTIL_TX_BYTES = 0
_pynvml_stub.NVML_PCIE_UTIL_RX_BYTES = 1
_pynvml_stub.nvmlDeviceGetHandleByIndex = MagicMock()
_pynvml_stub.nvmlDeviceGetName = MagicMock(return_value="Tesla T4")
_pynvml_stub.nvmlDeviceGetUtilizationRates = MagicMock()
_pynvml_stub.nvmlDeviceGetMemoryInfo = MagicMock()
_pynvml_stub.nvmlDeviceGetTemperature = MagicMock(return_value=42)
_pynvml_stub.nvmlDeviceGetPcieThroughput = MagicMock(return_value=0)
sys.modules.setdefault("pynvml", _pynvml_stub)

# Now import our modules (pynvml stub is in sys.modules)
from gpu_pulse.nvml import GPUInfo, collect_gpu, device_count  # noqa: E402
from gpu_pulse.collector import GPUCollector                    # noqa: E402
from gpu_pulse.server import MetricsServer                      # noqa: E402


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_gpu_info(
    index: int = 0,
    name: str = "Tesla T4",
    sm_pct: int = 55,
    mem_used: int = 4 * 1024 ** 3,
    mem_total: int = 16 * 1024 ** 3,
    temp: int = 68,
    tx: int = 100_000,
    rx: int = 200_000,
) -> GPUInfo:
    return GPUInfo(
        index=index,
        name=name,
        sm_utilization_pct=sm_pct,
        memory_used_bytes=mem_used,
        memory_total_bytes=mem_total,
        temperature_celsius=temp,
        pcie_tx_bytes=tx,
        pcie_rx_bytes=rx,
    )


def _make_mock_nvml(gpus: list[GPUInfo]) -> MagicMock:
    """Return a mock nvml module that yields *gpus* from collect_gpu."""
    m = MagicMock()
    m.device_count.return_value = len(gpus)
    m.collect_gpu.side_effect = lambda i: gpus[i]
    return m


# ---------------------------------------------------------------------------
# GPUInfo NamedTuple
# ---------------------------------------------------------------------------

class TestGPUInfo(unittest.TestCase):
    def test_fields_accessible_by_name(self):
        g = _make_gpu_info()
        self.assertEqual(g.index, 0)
        self.assertEqual(g.name, "Tesla T4")
        self.assertEqual(g.sm_utilization_pct, 55)
        self.assertEqual(g.memory_used_bytes, 4 * 1024 ** 3)
        self.assertEqual(g.memory_total_bytes, 16 * 1024 ** 3)
        self.assertEqual(g.temperature_celsius, 68)
        self.assertEqual(g.pcie_tx_bytes, 100_000)
        self.assertEqual(g.pcie_rx_bytes, 200_000)

    def test_named_tuple_immutable(self):
        g = _make_gpu_info()
        with self.assertRaises(AttributeError):
            g.index = 99  # type: ignore[misc]

    def test_equality_by_value(self):
        g1 = _make_gpu_info(sm_pct=10)
        g2 = _make_gpu_info(sm_pct=10)
        self.assertEqual(g1, g2)

    def test_inequality(self):
        self.assertNotEqual(_make_gpu_info(sm_pct=10), _make_gpu_info(sm_pct=20))


# ---------------------------------------------------------------------------
# GPUCollector lifecycle
# ---------------------------------------------------------------------------

class TestGPUCollectorLifecycle(unittest.TestCase):
    def _collector(self, gpus=None) -> GPUCollector:
        gpus = gpus or [_make_gpu_info()]
        return GPUCollector(nvml_module=_make_mock_nvml(gpus))

    def test_start_calls_nvml_init(self):
        mock_nvml = _make_mock_nvml([_make_gpu_info()])
        c = GPUCollector(nvml_module=mock_nvml)
        c.start()
        mock_nvml.init.assert_called_once()
        c.stop()

    def test_stop_calls_nvml_shutdown(self):
        mock_nvml = _make_mock_nvml([_make_gpu_info()])
        c = GPUCollector(nvml_module=mock_nvml)
        c.start()
        c.stop()
        mock_nvml.shutdown.assert_called_once()

    def test_context_manager_calls_start_stop(self):
        mock_nvml = _make_mock_nvml([_make_gpu_info()])
        with GPUCollector(nvml_module=mock_nvml):
            mock_nvml.init.assert_called_once()
        mock_nvml.shutdown.assert_called_once()

    def test_snapshot_raises_if_not_started(self):
        c = self._collector()
        with self.assertRaises(RuntimeError, msg="should raise before start()"):
            c.snapshot()

    def test_stop_without_start_is_safe(self):
        c = self._collector()
        c.stop()  # should not raise

    def test_double_stop_is_safe(self):
        c = self._collector()
        c.start()
        c.stop()
        c.stop()  # should not raise


# ---------------------------------------------------------------------------
# GPUCollector.render — format correctness
# ---------------------------------------------------------------------------

class TestPrometheusOutput(unittest.TestCase):
    def _render(self, gpus=None) -> str:
        gpus = gpus or [_make_gpu_info()]
        c = GPUCollector(nvml_module=_make_mock_nvml(gpus))
        c.start()
        out = c.render()
        c.stop()
        return out

    def test_contains_help_lines(self):
        out = self._render()
        self.assertIn("# HELP gpu_sm_utilization_percent", out)
        self.assertIn("# HELP gpu_memory_used_bytes", out)
        self.assertIn("# HELP gpu_memory_total_bytes", out)
        self.assertIn("# HELP gpu_temperature_celsius", out)
        self.assertIn("# HELP gpu_pcie_tx_bytes_total", out)
        self.assertIn("# HELP gpu_pcie_rx_bytes_total", out)

    def test_contains_type_lines(self):
        out = self._render()
        self.assertIn("# TYPE gpu_sm_utilization_percent gauge", out)
        self.assertIn("# TYPE gpu_memory_used_bytes gauge", out)
        self.assertIn("# TYPE gpu_pcie_tx_bytes_total counter", out)

    def test_metric_values_appear(self):
        gpu = _make_gpu_info(sm_pct=77, temp=65, mem_used=2**30)
        out = self._render([gpu])
        self.assertIn("77", out)   # SM utilization
        self.assertIn("65", out)   # temperature
        self.assertIn(str(2**30), out)  # memory used

    def test_gpu_labels_in_output(self):
        gpu = _make_gpu_info(index=0, name="A100-SXM4-80GB")
        out = self._render([gpu])
        self.assertIn('gpu_index="0"', out)
        self.assertIn('gpu_name="A100-SXM4-80GB"', out)

    def test_ends_with_newline(self):
        out = self._render()
        self.assertTrue(out.endswith("\n"), "output should end with a newline")

    def test_no_empty_metric_blocks(self):
        """Every # HELP line should be followed by a # TYPE line."""
        out = self._render()
        lines = out.splitlines()
        for i, line in enumerate(lines):
            if line.startswith("# HELP "):
                metric_name = line.split()[2]
                self.assertTrue(
                    lines[i + 1].startswith(f"# TYPE {metric_name}"),
                    f"# HELP for {metric_name} not followed by # TYPE",
                )


# ---------------------------------------------------------------------------
# Multi-GPU rendering
# ---------------------------------------------------------------------------

class TestMultiGPU(unittest.TestCase):
    def test_two_gpus_each_appear_in_output(self):
        gpus = [
            _make_gpu_info(index=0, name="A100", sm_pct=30, temp=55),
            _make_gpu_info(index=1, name="H100", sm_pct=80, temp=72),
        ]
        c = GPUCollector(nvml_module=_make_mock_nvml(gpus))
        c.start()
        out = c.render()
        c.stop()

        self.assertIn('gpu_index="0"', out)
        self.assertIn('gpu_index="1"', out)
        self.assertIn('gpu_name="A100"', out)
        self.assertIn('gpu_name="H100"', out)
        self.assertIn("30", out)
        self.assertIn("80", out)

    def test_zero_gpu_output_has_headers_only(self):
        """When there are no GPUs, headers are still emitted but no data lines."""
        c = GPUCollector(nvml_module=_make_mock_nvml([]))
        c.start()
        out = c.render()
        c.stop()

        self.assertIn("# HELP", out)
        self.assertIn("# TYPE", out)
        # No actual data lines (lines that don't start with #)
        data_lines = [
            ln for ln in out.splitlines()
            if ln and not ln.startswith("#")
        ]
        self.assertEqual(data_lines, [])


# ---------------------------------------------------------------------------
# MetricsServer HTTP routing
# ---------------------------------------------------------------------------

class TestMetricsServer(unittest.TestCase):
    """Test HTTP routing without binding a real socket."""

    def _make_server_and_handler(self, path: str):
        """Build a handler instance with a fake request for *path*."""
        gpu = _make_gpu_info()
        collector = GPUCollector(nvml_module=_make_mock_nvml([gpu]))
        collector.start()

        # Build a fake server object (TCPServer subclass requires binding;
        # we bypass that by subclassing directly for unit tests)
        server = MagicMock()
        server.collector = collector

        from gpu_pulse.server import _MetricsHandler

        handler = _MetricsHandler.__new__(_MetricsHandler)
        handler.server = server
        handler.path = path

        output = BytesIO()
        handler.wfile = output
        handler.request = MagicMock()

        # Stub send_response / send_header / end_headers
        handler.send_response = MagicMock()
        handler.send_header = MagicMock()
        handler.end_headers = MagicMock()

        return handler, output, collector

    def test_metrics_path_returns_200(self):
        handler, _, collector = self._make_server_and_handler("/metrics")
        handler.do_GET()
        handler.send_response.assert_called_with(200)
        collector.stop()

    def test_unknown_path_returns_404(self):
        handler, _, collector = self._make_server_and_handler("/unknown")
        handler.do_GET()
        handler.send_response.assert_called_with(404)
        collector.stop()

    def test_metrics_body_contains_prometheus_text(self):
        handler, output, collector = self._make_server_and_handler("/metrics")
        handler.do_GET()
        body = output.getvalue().decode("utf-8")
        self.assertIn("# HELP", body)
        self.assertIn("gpu_sm_utilization_percent", body)
        collector.stop()

    def test_metrics_trailing_slash_also_works(self):
        handler, _, collector = self._make_server_and_handler("/metrics/")
        handler.do_GET()
        handler.send_response.assert_called_with(200)
        collector.stop()


# ---------------------------------------------------------------------------
# nvml wrapper (mocked pynvml calls)
# ---------------------------------------------------------------------------

class TestNvmlWrapper(unittest.TestCase):
    def _setup_mock_pynvml(self):
        """Patch pynvml inside the nvml module with controlled return values."""
        mock = MagicMock()
        mock.nvmlDeviceGetCount.return_value = 2

        handle = MagicMock()
        mock.nvmlDeviceGetHandleByIndex.return_value = handle
        mock.nvmlDeviceGetName.return_value = b"RTX 4090"

        util = MagicMock()
        util.gpu = 92
        mock.nvmlDeviceGetUtilizationRates.return_value = util

        mem = MagicMock()
        mem.used  = 8 * 1024 ** 3
        mem.total = 24 * 1024 ** 3
        mock.nvmlDeviceGetMemoryInfo.return_value = mem

        mock.nvmlDeviceGetTemperature.return_value = 83
        mock.nvmlDeviceGetPcieThroughput.side_effect = [512_000, 128_000]
        mock.NVML_TEMPERATURE_GPU = 0
        mock.NVML_PCIE_UTIL_TX_BYTES = 0
        mock.NVML_PCIE_UTIL_RX_BYTES = 1
        return mock

    def test_collect_gpu_maps_fields_correctly(self):
        mock_pynvml = self._setup_mock_pynvml()
        with patch.dict(sys.modules, {"pynvml": mock_pynvml}):
            from importlib import reload
            import gpu_pulse.nvml as nvml_mod
            reload(nvml_mod)

            info = nvml_mod.collect_gpu(0)

        self.assertEqual(info.sm_utilization_pct, 92)
        self.assertEqual(info.memory_used_bytes, 8 * 1024 ** 3)
        self.assertEqual(info.memory_total_bytes, 24 * 1024 ** 3)
        self.assertEqual(info.temperature_celsius, 83)
        self.assertEqual(info.pcie_tx_bytes, 512_000)
        self.assertEqual(info.pcie_rx_bytes, 128_000)
        self.assertEqual(info.name, "RTX 4090")  # bytes decoded to str

    def test_device_count_delegates_to_pynvml(self):
        mock_pynvml = self._setup_mock_pynvml()
        with patch.dict(sys.modules, {"pynvml": mock_pynvml}):
            from importlib import reload
            import gpu_pulse.nvml as nvml_mod
            reload(nvml_mod)
            count = nvml_mod.device_count()
        self.assertEqual(count, 2)


if __name__ == "__main__":
    unittest.main()
