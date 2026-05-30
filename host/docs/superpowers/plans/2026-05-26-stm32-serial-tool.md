# STM32 Serial Tool Implementation Plan

> **Historical note:** This file is the original implementation plan. Current protocol truth lives in
> `AGENTS.md` and `REVIEW.md`: ADS8588S voltage range is `+-5V`, and ADC payload `uint16`
> values are little-endian STM32 memory dumps. Do not copy older `+-10V` or big-endian snippets
> from this archived plan into current code.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a standalone PyQt6 STM32 serial debug tool that improves `plot_adc.py` with a trigger-based ADC capture GUI, waveform display, logs, diagnostics, and export.

**Architecture:** The project is split into focused modules: protocol parsing, simulated frame generation, serial worker, waveform widget, exporters, and the main window. Protocol behavior is tested without hardware first; GUI and serial integration are then built around those stable interfaces.

**Tech Stack:** Python 3.12, PyQt6, pyserial, pyqtgraph, numpy, pytest, Conda environment at `D:\Projects\stm32_serial_tool\.conda`.

---

## File Structure

- `D:\Projects\stm32_serial_tool\main.py`
  - Application entry point.
- `D:\Projects\stm32_serial_tool\app\__init__.py`
  - Marks `app` as a package.
- `D:\Projects\stm32_serial_tool\app\config.py`
  - Default protocol and UI configuration constants.
- `D:\Projects\stm32_serial_tool\app\adc_protocol.py`
  - Frame constants, voltage conversion, frame finding, frame parsing, statistics, and synthetic frame building.
- `D:\Projects\stm32_serial_tool\app\serial_worker.py`
  - Qt worker object that owns the serial port and handles serial IO off the GUI thread.
- `D:\Projects\stm32_serial_tool\app\waveform_view.py`
  - pyqtgraph-based eight-channel waveform widget.
- `D:\Projects\stm32_serial_tool\app\exporters.py`
  - CSV and PNG export helpers.
- `D:\Projects\stm32_serial_tool\app\main_window.py`
  - Main PyQt window, layout, signal wiring, and user actions.
- `D:\Projects\stm32_serial_tool\tests\test_adc_protocol.py`
  - Hardware-free protocol tests.
- `D:\Projects\stm32_serial_tool\environment.yml`
  - Conda environment manifest.
- `D:\Projects\stm32_serial_tool\README.md`
  - Run instructions and protocol notes.

---

### Task 1: Project Skeleton And Environment Manifest

**Files:**
- Create: `D:\Projects\stm32_serial_tool\app\__init__.py`
- Create: `D:\Projects\stm32_serial_tool\app\config.py`
- Create: `D:\Projects\stm32_serial_tool\main.py`
- Create: `D:\Projects\stm32_serial_tool\environment.yml`
- Create: `D:\Projects\stm32_serial_tool\README.md`

- [ ] **Step 1: Create package skeleton**

Create `app\__init__.py`:

```python
"""STM32 serial debug tool package."""
```

Create `app\config.py`:

```python
DEFAULT_PORT = "COM3"
DEFAULT_BAUDRATE = 115200
DEFAULT_CHANNELS = 8
DEFAULT_FRAMES = 1000
DEFAULT_VREF = 5.0
DEFAULT_SAMPLE_RATE_HZ = 200_000
DEFAULT_TRIGGER_COMMAND = "s"

READ_CHUNK_SIZE = 512
FRAME_TIMEOUT_MS = 5000
```

- [ ] **Step 2: Create minimal application entry point**

Create `main.py`:

```python
from PyQt6.QtWidgets import QApplication

from app.main_window import MainWindow


def main() -> int:
    app = QApplication([])
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 3: Create Conda manifest**

Create `environment.yml`:

```yaml
name: stm32-serial-tool
channels:
  - conda-forge
dependencies:
  - python=3.12
  - pyqt
  - pyqtgraph
  - pyserial
  - numpy
  - pytest
```

- [ ] **Step 4: Create README**

Create `README.md`:

```markdown
# STM32 Serial Tool

PyQt6-based STM32 serial debug tool for trigger-based ADC capture.

## Protocol Baseline

- Header: `AA 55`
- Footer: `55 AA`
- Channels: 8
- Samples per frame: 1000
- Payload bytes: 16000
- Trigger command: `s`
- Default serial: `COM3 @ 115200`
- Voltage range: `+-5V`

## Run

```powershell
& ".\.conda\python.exe" main.py
```

## Test

```powershell
& ".\.conda\python.exe" -m pytest -q
```
```

- [ ] **Step 5: Commit**

Run:

```powershell
git -C "D:\Projects\stm32_serial_tool" add app main.py environment.yml README.md
git -C "D:\Projects\stm32_serial_tool" commit -m "chore: create project skeleton"
```

Expected: commit succeeds if the project has been initialized as a git repository. If it is not a git repository, initialize it first with `git -C "D:\Projects\stm32_serial_tool" init`.

---

### Task 2: ADC Protocol Tests

**Files:**
- Create: `D:\Projects\stm32_serial_tool\tests\test_adc_protocol.py`
- Create: `D:\Projects\stm32_serial_tool\tests\__init__.py`

- [ ] **Step 1: Write failing protocol tests**

Create `tests\__init__.py`:

```python
"""Tests for STM32 serial tool."""
```

Create `tests\test_adc_protocol.py`:

```python
import struct

import numpy as np

from app.adc_protocol import (
    CHANNELS,
    FOOTER,
    FRAMES,
    HEADER,
    build_synthetic_frame,
    code_to_voltage,
    find_frame,
    frame_statistics,
    parse_frame,
)


def test_code_to_voltage_interprets_signed_big_endian_values():
    assert code_to_voltage(0x0000) == 0.0
    assert code_to_voltage(0x4000) == 5.0
    assert code_to_voltage(0x8000) == -10.0
    assert code_to_voltage(0xC000) == -5.0


def test_find_frame_returns_none_for_partial_frame():
    partial = bytearray(HEADER + b"\x00\x01")
    frame, remainder = find_frame(partial)
    assert frame is None
    assert remainder == partial


def test_find_frame_extracts_valid_frame_and_remainder():
    payload = bytes(FRAMES * CHANNELS * 2)
    trailing = b"abc"
    frame, remainder = find_frame(bytearray(b"noise" + HEADER + payload + FOOTER + trailing))
    assert frame == payload
    assert remainder == bytearray(trailing)


def test_find_frame_recovers_from_bad_footer_alignment():
    payload = bytes(FRAMES * CHANNELS * 2)
    bad = HEADER + payload + b"\x00\x00"
    good = HEADER + payload + FOOTER
    frame, remainder = find_frame(bytearray(bad + good))
    assert frame is None
    assert remainder.startswith(bytearray(payload[:4]))


def test_parse_frame_returns_volts_array():
    values = []
    for i in range(FRAMES):
        for ch in range(CHANNELS):
            raw = 0x4000 if ch % 2 == 0 else 0xC000
            values.append(struct.pack(">H", raw))
    frame = b"".join(values)
    parsed = parse_frame(frame)
    assert parsed.shape == (FRAMES, CHANNELS)
    assert parsed.dtype == np.float32
    assert parsed[0, 0] == 5.0
    assert parsed[0, 1] == -5.0


def test_build_synthetic_frame_round_trips_through_parser():
    packet = build_synthetic_frame(sample_rate_hz=200_000)
    frame, remainder = find_frame(bytearray(packet))
    assert remainder == bytearray()
    parsed = parse_frame(frame)
    assert parsed.shape == (FRAMES, CHANNELS)
    assert np.isfinite(parsed).all()


def test_frame_statistics_uses_millivolts():
    data = np.array([[0.001, -0.002], [0.003, 0.004]], dtype=np.float32)
    stats = frame_statistics(data)
    assert stats[0]["channel"] == 1
    assert stats[0]["min_mv"] == 1.0
    assert stats[0]["max_mv"] == 3.0
    assert stats[0]["mean_mv"] == 2.0
    assert stats[0]["ptp_mv"] == 2.0
```

- [ ] **Step 2: Run tests to verify failure**

Run:

```powershell
& "D:\Projects\stm32_serial_tool\.conda\python.exe" -m pytest tests\test_adc_protocol.py -q
```

Expected: FAIL with `ModuleNotFoundError: No module named 'app.adc_protocol'`.

- [ ] **Step 3: Commit failing tests**

Run:

```powershell
git -C "D:\Projects\stm32_serial_tool" add tests
git -C "D:\Projects\stm32_serial_tool" commit -m "test: define adc protocol behavior"
```

---

### Task 3: ADC Protocol Implementation

**Files:**
- Create: `D:\Projects\stm32_serial_tool\app\adc_protocol.py`
- Test: `D:\Projects\stm32_serial_tool\tests\test_adc_protocol.py`

- [ ] **Step 1: Implement protocol module**

Create `app\adc_protocol.py`:

```python
from __future__ import annotations

import math
import struct

import numpy as np

from app.config import DEFAULT_CHANNELS, DEFAULT_FRAMES, DEFAULT_VREF

HEADER = bytes([0xAA, 0x55])
FOOTER = bytes([0x55, 0xAA])
CHANNELS = DEFAULT_CHANNELS
FRAMES = DEFAULT_FRAMES
FRAME_BYTES = CHANNELS * 2
TOTAL_BYTES = FRAMES * FRAME_BYTES


def code_to_voltage(raw_uint16: int, vref: float = DEFAULT_VREF) -> float:
    signed = struct.unpack(">h", struct.pack(">H", raw_uint16))[0]
    return signed / 32768.0 * vref


def find_frame(buf: bytearray) -> tuple[bytes | None, bytearray]:
    start = buf.find(HEADER)
    if start == -1:
        keep = bytearray()
        if buf.endswith(HEADER[:1]):
            keep.extend(HEADER[:1])
        return None, keep

    end = start + len(HEADER) + TOTAL_BYTES
    required = end + len(FOOTER)
    if len(buf) < required:
        return None, buf[start:]

    if buf[end:required] == FOOTER:
        frame = bytes(buf[start + len(HEADER):end])
        return frame, bytearray(buf[required:])

    return None, bytearray(buf[start + 1:])


def parse_frame(frame_bytes: bytes, vref: float = DEFAULT_VREF) -> np.ndarray:
    if len(frame_bytes) != TOTAL_BYTES:
        raise ValueError(f"Expected {TOTAL_BYTES} frame bytes, got {len(frame_bytes)}")

    raw = np.frombuffer(frame_bytes, dtype=">u2").reshape(FRAMES, CHANNELS)
    signed = raw.astype(np.uint16).view(np.int16).astype(np.float32)
    return signed / 32768.0 * float(vref)


def frame_statistics(data_volts: np.ndarray) -> list[dict[str, float | int]]:
    data_mv = data_volts.astype(np.float32) * 1000.0
    stats: list[dict[str, float | int]] = []
    for idx in range(data_mv.shape[1]):
        channel = data_mv[:, idx]
        stats.append(
            {
                "channel": idx + 1,
                "min_mv": round(float(np.min(channel)), 3),
                "max_mv": round(float(np.max(channel)), 3),
                "mean_mv": round(float(np.mean(channel)), 3),
                "ptp_mv": round(float(np.ptp(channel)), 3),
            }
        )
    return stats


def build_synthetic_frame(sample_rate_hz: int = 200_000, vref: float = DEFAULT_VREF) -> bytes:
    del sample_rate_hz
    t = np.linspace(0, 1, FRAMES, endpoint=False, dtype=np.float32)
    signals = []
    for ch in range(CHANNELS):
        amplitude = 0.2 + ch * 0.05
        signal = amplitude * np.sin(2 * math.pi * (ch + 1) * t)
        signals.append(signal)
    volts = np.stack(signals, axis=1)
    clipped = np.clip(volts / float(vref), -1.0, 0.999969)
    signed = (clipped * 32768.0).astype(">i2")
    payload = signed.astype(">i2").tobytes()
    return HEADER + payload + FOOTER
```

- [ ] **Step 2: Run protocol tests**

Run:

```powershell
& "D:\Projects\stm32_serial_tool\.conda\python.exe" -m pytest tests\test_adc_protocol.py -q
```

Expected: all tests PASS.

- [ ] **Step 3: Commit protocol implementation**

Run:

```powershell
git -C "D:\Projects\stm32_serial_tool" add app\adc_protocol.py tests\test_adc_protocol.py
git -C "D:\Projects\stm32_serial_tool" commit -m "feat: implement adc protocol parser"
```

---

### Task 4: Serial Worker

**Files:**
- Create: `D:\Projects\stm32_serial_tool\app\serial_worker.py`

- [ ] **Step 1: Implement serial worker**

Create `app\serial_worker.py`:

```python
from __future__ import annotations

import re

import serial
import serial.tools.list_ports
from PyQt6.QtCore import QObject, QTimer, pyqtSignal, pyqtSlot

from app.adc_protocol import find_frame, parse_frame
from app.config import DEFAULT_SAMPLE_RATE_HZ, READ_CHUNK_SIZE


RATE_RE = re.compile(r"rate=(\d+)Hz")


def list_serial_ports() -> list[str]:
    return [port.device for port in serial.tools.list_ports.comports()]


class SerialWorker(QObject):
    connected = pyqtSignal(str)
    disconnected = pyqtSignal()
    text_received = pyqtSignal(str)
    frame_received = pyqtSignal(object, int)
    status = pyqtSignal(str)
    error = pyqtSignal(str)

    def __init__(self) -> None:
        super().__init__()
        self._serial: serial.Serial | None = None
        self._timer = QTimer(self)
        self._timer.setInterval(10)
        self._timer.timeout.connect(self._read_available)
        self._buffer = bytearray()
        self._text_buffer = bytearray()
        self._sample_rate_hz = DEFAULT_SAMPLE_RATE_HZ

    @pyqtSlot(str, int)
    def open_port(self, port: str, baudrate: int) -> None:
        if self._serial and self._serial.is_open:
            self.close_port()
        try:
            self._serial = serial.Serial(port, baudrate, timeout=0)
            self._buffer.clear()
            self._text_buffer.clear()
            self._timer.start()
            self.connected.emit(f"{port} @ {baudrate}")
            self.status.emit("Serial port opened")
        except Exception as exc:
            self._serial = None
            self.error.emit(f"Open port failed: {exc}")

    @pyqtSlot()
    def close_port(self) -> None:
        self._timer.stop()
        if self._serial:
            try:
                if self._serial.is_open:
                    self._serial.close()
            except Exception as exc:
                self.error.emit(f"Close port failed: {exc}")
        self._serial = None
        self.disconnected.emit()
        self.status.emit("Serial port closed")

    @pyqtSlot(str)
    def send_text(self, text: str) -> None:
        if not self._serial or not self._serial.is_open:
            self.error.emit("Serial port is not open")
            return
        try:
            self._serial.write(text.encode("ascii", errors="ignore"))
            self.status.emit(f"TX: {text!r}")
        except Exception as exc:
            self.error.emit(f"Send failed: {exc}")

    @pyqtSlot()
    def send_trigger(self) -> None:
        self.send_text("s")

    def _read_available(self) -> None:
        if not self._serial or not self._serial.is_open:
            return
        try:
            chunk = self._serial.read(READ_CHUNK_SIZE)
        except Exception as exc:
            self.error.emit(f"Read failed: {exc}")
            self.close_port()
            return

        if not chunk:
            return

        self._consume_text(chunk)
        self._buffer.extend(chunk)

        while True:
            frame, self._buffer = find_frame(self._buffer)
            if frame is None:
                break
            try:
                data = parse_frame(frame)
            except ValueError as exc:
                self.error.emit(str(exc))
                continue
            self.frame_received.emit(data, self._sample_rate_hz)

    def _consume_text(self, chunk: bytes) -> None:
        for byte in chunk:
            if byte in (10, 13):
                if self._text_buffer:
                    line = self._text_buffer.decode("ascii", errors="ignore").strip()
                    self._text_buffer.clear()
                    if line and all(32 <= ord(ch) < 127 for ch in line):
                        match = RATE_RE.search(line)
                        if match:
                            self._sample_rate_hz = int(match.group(1))
                        self.text_received.emit(line)
            elif 32 <= byte < 127:
                self._text_buffer.append(byte)
            elif len(self._text_buffer) > 0:
                self._text_buffer.clear()
```

- [ ] **Step 2: Import check**

Run:

```powershell
& "D:\Projects\stm32_serial_tool\.conda\python.exe" -c "from app.serial_worker import SerialWorker, list_serial_ports; print(list_serial_ports())"
```

Expected: command prints a Python list of serial port names and exits without import errors.

- [ ] **Step 3: Commit serial worker**

Run:

```powershell
git -C "D:\Projects\stm32_serial_tool" add app\serial_worker.py
git -C "D:\Projects\stm32_serial_tool" commit -m "feat: add serial worker"
```

---

### Task 5: Waveform View

**Files:**
- Create: `D:\Projects\stm32_serial_tool\app\waveform_view.py`

- [ ] **Step 1: Implement waveform widget**

Create `app\waveform_view.py`:

```python
from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PyQt6.QtWidgets import QVBoxLayout, QWidget

from app.config import DEFAULT_CHANNELS


class WaveformView(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._plots: list[pg.PlotItem] = []
        self._curves: list[pg.PlotDataItem] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._graphics = pg.GraphicsLayoutWidget()
        layout.addWidget(self._graphics)

        colors = ["#d62728", "#1f77b4", "#2ca02c", "#ff7f0e", "#9467bd", "#17becf", "#8c564b", "#7f7f7f"]
        for index in range(DEFAULT_CHANNELS):
            plot = self._graphics.addPlot(row=index, col=0)
            plot.showGrid(x=True, y=True, alpha=0.25)
            plot.setLabel("left", f"CH{index + 1}", units="mV")
            if index == DEFAULT_CHANNELS - 1:
                plot.setLabel("bottom", "Time", units="us")
            curve = plot.plot([], [], pen=pg.mkPen(colors[index], width=1.2))
            self._plots.append(plot)
            self._curves.append(curve)

    def set_data(self, data_volts: np.ndarray, sample_rate_hz: int) -> None:
        if data_volts.ndim != 2:
            raise ValueError("Waveform data must be a 2D array")
        sample_count, channel_count = data_volts.shape
        x_us = np.arange(sample_count, dtype=np.float32) / float(sample_rate_hz) * 1_000_000.0
        data_mv = data_volts * 1000.0

        for index in range(min(channel_count, len(self._curves))):
            y = data_mv[:, index]
            self._curves[index].setData(x_us, y)
            mean_val = float(np.mean(y))
            peak = max(float(np.max(y) - mean_val), float(mean_val - np.min(y)))
            margin = max(peak * 1.3, 5.0)
            self._plots[index].setYRange(mean_val - margin, mean_val + margin, padding=0)

    def clear(self) -> None:
        for curve in self._curves:
            curve.setData([], [])
```

- [ ] **Step 2: Import check**

Run:

```powershell
& "D:\Projects\stm32_serial_tool\.conda\python.exe" -c "from app.waveform_view import WaveformView; print(WaveformView.__name__)"
```

Expected: prints `WaveformView`.

- [ ] **Step 3: Commit waveform view**

Run:

```powershell
git -C "D:\Projects\stm32_serial_tool" add app\waveform_view.py
git -C "D:\Projects\stm32_serial_tool" commit -m "feat: add waveform view"
```

---

### Task 6: Export Helpers

**Files:**
- Create: `D:\Projects\stm32_serial_tool\app\exporters.py`

- [ ] **Step 1: Implement CSV and PNG helpers**

Create `app\exporters.py`:

```python
from __future__ import annotations

from pathlib import Path

import numpy as np
from pyqtgraph.exporters import ImageExporter


def save_frame_csv(path: str | Path, data_volts: np.ndarray, sample_rate_hz: int) -> None:
    output = Path(path)
    sample_count, channel_count = data_volts.shape
    time_us = np.arange(sample_count, dtype=np.float32) / float(sample_rate_hz) * 1_000_000.0
    header = ["time_us"] + [f"ch{idx + 1}_mv" for idx in range(channel_count)]
    data_mv = data_volts * 1000.0
    table = np.column_stack([time_us, data_mv])
    np.savetxt(output, table, delimiter=",", header=",".join(header), comments="", fmt="%.6f")


def save_waveform_png(path: str | Path, graphics_item: object) -> None:
    exporter = ImageExporter(graphics_item)
    exporter.export(str(path))
```

- [ ] **Step 2: CSV smoke check**

Run:

```powershell
& "D:\Projects\stm32_serial_tool\.conda\python.exe" -c "import numpy as np; from app.exporters import save_frame_csv; save_frame_csv('D:/Projects/stm32_serial_tool/test_capture.csv', np.zeros((2, 2), dtype=np.float32), 200000); print('ok')"
```

Expected: prints `ok` and creates `D:\Projects\stm32_serial_tool\test_capture.csv`.

- [ ] **Step 3: Remove smoke output**

Run:

```powershell
Remove-Item -LiteralPath "D:\Projects\stm32_serial_tool\test_capture.csv"
```

Expected: smoke CSV file is removed.

- [ ] **Step 4: Commit exporters**

Run:

```powershell
git -C "D:\Projects\stm32_serial_tool" add app\exporters.py
git -C "D:\Projects\stm32_serial_tool" commit -m "feat: add capture exporters"
```

---

### Task 7: Main Window

**Files:**
- Create: `D:\Projects\stm32_serial_tool\app\main_window.py`
- Modify: `D:\Projects\stm32_serial_tool\main.py`

- [ ] **Step 1: Implement main window**

Create `app\main_window.py`:

```python
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
from PyQt6.QtCore import QThread, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QPlainTextEdit,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.adc_protocol import frame_statistics
from app.config import DEFAULT_BAUDRATE, DEFAULT_PORT, DEFAULT_SAMPLE_RATE_HZ
from app.exporters import save_frame_csv, save_waveform_png
from app.serial_worker import SerialWorker, list_serial_ports
from app.waveform_view import WaveformView


class MainWindow(QMainWindow):
    open_requested = pyqtSignal(str, int)
    close_requested = pyqtSignal()
    send_text_requested = pyqtSignal(str)
    trigger_requested = pyqtSignal()

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("STM32 Serial Tool")
        self.resize(1400, 900)

        self._latest_frame: np.ndarray | None = None
        self._latest_rate = DEFAULT_SAMPLE_RATE_HZ

        self._worker_thread = QThread(self)
        self._worker = SerialWorker()
        self._worker.moveToThread(self._worker_thread)
        self._worker_thread.start()

        self._build_ui()
        self._connect_signals()
        self.refresh_ports()
        self._set_connected(False)

    def closeEvent(self, event) -> None:  # noqa: N802
        self.close_requested.emit()
        self._worker_thread.quit()
        self._worker_thread.wait(1500)
        super().closeEvent(event)

    def _build_ui(self) -> None:
        root = QWidget()
        layout = QVBoxLayout(root)

        toolbar = QHBoxLayout()
        self.port_combo = QComboBox()
        self.port_combo.setEditable(True)
        self.port_combo.setMinimumWidth(120)
        self.baud_combo = QComboBox()
        self.baud_combo.setEditable(True)
        self.baud_combo.addItems(["9600", "57600", "115200", "230400", "460800", "921600"])
        self.baud_combo.setCurrentText(str(DEFAULT_BAUDRATE))

        self.refresh_button = QPushButton("Refresh")
        self.connect_button = QPushButton("Connect")
        self.trigger_button = QPushButton("Trigger s")
        self.save_csv_button = QPushButton("Save CSV")
        self.save_png_button = QPushButton("Save PNG")
        self.status_label = QLabel("Disconnected")

        for widget in (
            QLabel("Port"),
            self.port_combo,
            QLabel("Baud"),
            self.baud_combo,
            self.refresh_button,
            self.connect_button,
            self.trigger_button,
            self.save_csv_button,
            self.save_png_button,
            self.status_label,
        ):
            toolbar.addWidget(widget)
        toolbar.addStretch(1)
        layout.addLayout(toolbar)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.waveform = WaveformView()
        splitter.addWidget(self.waveform)

        side = QWidget()
        side_layout = QVBoxLayout(side)
        self.log_edit = QPlainTextEdit()
        self.log_edit.setReadOnly(True)
        self.log_edit.setMaximumBlockCount(2000)
        side_layout.addWidget(self._wrap_group("Serial Log", self.log_edit))

        self.stats_table = QTableWidget(8, 5)
        self.stats_table.setHorizontalHeaderLabels(["CH", "Min mV", "Max mV", "Mean mV", "P-P mV"])
        side_layout.addWidget(self._wrap_group("Latest Frame", self.stats_table))
        splitter.addWidget(side)
        splitter.setSizes([950, 450])
        layout.addWidget(splitter, 1)

        bottom = QGridLayout()
        self.command_input = QLineEdit()
        self.command_input.setPlaceholderText("Command")
        self.send_button = QPushButton("Send")
        self.quick_trigger_button = QPushButton("s")
        bottom.addWidget(QLabel("Command"), 0, 0)
        bottom.addWidget(self.command_input, 0, 1)
        bottom.addWidget(self.send_button, 0, 2)
        bottom.addWidget(self.quick_trigger_button, 0, 3)
        layout.addLayout(bottom)

        self.setCentralWidget(root)

    def _wrap_group(self, title: str, widget: QWidget) -> QGroupBox:
        box = QGroupBox(title)
        layout = QVBoxLayout(box)
        layout.addWidget(widget)
        return box

    def _connect_signals(self) -> None:
        self.refresh_button.clicked.connect(self.refresh_ports)
        self.connect_button.clicked.connect(self.toggle_connection)
        self.trigger_button.clicked.connect(self.trigger_requested)
        self.quick_trigger_button.clicked.connect(self.trigger_requested)
        self.send_button.clicked.connect(self.send_command)
        self.command_input.returnPressed.connect(self.send_command)
        self.save_csv_button.clicked.connect(self.save_csv)
        self.save_png_button.clicked.connect(self.save_png)

        self.open_requested.connect(self._worker.open_port)
        self.close_requested.connect(self._worker.close_port)
        self.send_text_requested.connect(self._worker.send_text)
        self.trigger_requested.connect(self._worker.send_trigger)

        self._worker.connected.connect(self.on_connected)
        self._worker.disconnected.connect(lambda: self._set_connected(False))
        self._worker.text_received.connect(lambda line: self.append_log(f"[STM32] {line}"))
        self._worker.status.connect(lambda msg: self.append_log(f"[INFO] {msg}"))
        self._worker.error.connect(lambda msg: self.append_log(f"[ERROR] {msg}"))
        self._worker.frame_received.connect(self.on_frame_received)

    def refresh_ports(self) -> None:
        current = self.port_combo.currentText() or DEFAULT_PORT
        self.port_combo.clear()
        ports = list_serial_ports()
        self.port_combo.addItems(ports)
        if current in ports:
            self.port_combo.setCurrentText(current)
        elif DEFAULT_PORT:
            self.port_combo.setCurrentText(DEFAULT_PORT)

    def toggle_connection(self) -> None:
        if self.connect_button.text() == "Disconnect":
            self.close_requested.emit()
            return
        port = self.port_combo.currentText().strip()
        if not port:
            QMessageBox.warning(self, "Serial Port", "Please select or enter a serial port.")
            return
        try:
            baudrate = int(self.baud_combo.currentText())
        except ValueError:
            QMessageBox.warning(self, "Baud Rate", "Baud rate must be an integer.")
            return
        self.open_requested.emit(port, baudrate)

    def send_command(self) -> None:
        text = self.command_input.text()
        if text:
            self.send_text_requested.emit(text)
            self.append_log(f"[TX] {text!r}")
            self.command_input.clear()

    def on_connected(self, label: str) -> None:
        self._set_connected(True)
        self.status_label.setText(label)

    def _set_connected(self, connected: bool) -> None:
        self.connect_button.setText("Disconnect" if connected else "Connect")
        if not connected:
            self.status_label.setText("Disconnected")

    def on_frame_received(self, data: object, sample_rate_hz: int) -> None:
        frame = np.asarray(data, dtype=np.float32)
        self._latest_frame = frame
        self._latest_rate = sample_rate_hz
        self.waveform.set_data(frame, sample_rate_hz)
        self._update_stats(frame)
        self.append_log(f"[FRAME] {frame.shape[0]} samples x {frame.shape[1]} channels, rate={sample_rate_hz}Hz")

    def _update_stats(self, frame: np.ndarray) -> None:
        stats = frame_statistics(frame)
        self.stats_table.setRowCount(len(stats))
        for row, item in enumerate(stats):
            values = [
                item["channel"],
                item["min_mv"],
                item["max_mv"],
                item["mean_mv"],
                item["ptp_mv"],
            ]
            for col, value in enumerate(values):
                self.stats_table.setItem(row, col, QTableWidgetItem(str(value)))

    def append_log(self, message: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        self.log_edit.appendPlainText(f"{stamp} {message}")

    def save_csv(self) -> None:
        if self._latest_frame is None:
            QMessageBox.information(self, "Save CSV", "No captured frame to save.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save CSV", "capture.csv", "CSV files (*.csv)")
        if path:
            save_frame_csv(path, self._latest_frame, self._latest_rate)
            self.append_log(f"[SAVE] CSV {Path(path)}")

    def save_png(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save PNG", "waveform.png", "PNG files (*.png)")
        if path:
            save_waveform_png(path, self.waveform._graphics.scene())
            self.append_log(f"[SAVE] PNG {Path(path)}")
```

- [ ] **Step 2: Application import check**

Run:

```powershell
& "D:\Projects\stm32_serial_tool\.conda\python.exe" -c "from app.main_window import MainWindow; print(MainWindow.__name__)"
```

Expected: prints `MainWindow`.

- [ ] **Step 3: Commit main window**

Run:

```powershell
git -C "D:\Projects\stm32_serial_tool" add app\main_window.py main.py
git -C "D:\Projects\stm32_serial_tool" commit -m "feat: add main window"
```

---

### Task 8: Runtime Verification And Documentation

**Files:**
- Modify: `D:\Projects\stm32_serial_tool\README.md`

- [ ] **Step 1: Create or update Conda environment**

Run:

```powershell
& "D:\Tools\miniconda\Scripts\conda.exe" env update --prefix "D:\Projects\stm32_serial_tool\.conda" -f "D:\Projects\stm32_serial_tool\environment.yml" -c conda-forge --override-channels
```

Expected: Conda creates or updates the project-local environment.

- [ ] **Step 2: Run all tests**

Run:

```powershell
& "D:\Projects\stm32_serial_tool\.conda\python.exe" -m pytest -q
```

Expected: protocol tests pass.

- [ ] **Step 3: Launch app for smoke test**

Run:

```powershell
& "D:\Projects\stm32_serial_tool\.conda\python.exe" "D:\Projects\stm32_serial_tool\main.py"
```

Expected: the PyQt window opens. The port selector, baud selector, connect button, trigger button, log panel, stats table, and waveform area are visible.

- [ ] **Step 4: Update README with user workflow**

Modify `README.md`:

```markdown
# STM32 Serial Tool

PyQt6-based STM32 serial debug tool for trigger-based ADC capture.

## Protocol Baseline

- Header: `AA 55`
- Footer: `55 AA`
- Channels: 8
- Samples per frame: 1000
- Payload bytes: 16000
- Trigger command: `s`
- Default serial: `COM3 @ 115200`
- Voltage range: `+-5V`

## Environment

```powershell
& "D:\Tools\miniconda\Scripts\conda.exe" env update --prefix "D:\Projects\stm32_serial_tool\.conda" -f "D:\Projects\stm32_serial_tool\environment.yml" -c conda-forge --override-channels
```

## Run

```powershell
& "D:\Projects\stm32_serial_tool\.conda\python.exe" "D:\Projects\stm32_serial_tool\main.py"
```

## Test

```powershell
& "D:\Projects\stm32_serial_tool\.conda\python.exe" -m pytest -q
```

## Hardware Workflow

1. Connect the STM32 serial device.
2. Select the COM port and baud rate.
3. Click `Connect`.
4. Click `Trigger s`.
5. Wait for one full ADC frame.
6. Inspect the eight channel waveforms and latest-frame statistics.
7. Save CSV or PNG if needed.
```

- [ ] **Step 5: Commit documentation**

Run:

```powershell
git -C "D:\Projects\stm32_serial_tool" add README.md environment.yml
git -C "D:\Projects\stm32_serial_tool" commit -m "docs: add runtime workflow"
```

---

## Self-Review

Spec coverage:
- Serial open/close, COM refresh, trigger command, ADC frame parsing, stacked waveforms, STM32 logs, CSV/PNG export, editable configuration defaults, project Conda environment, and no-hardware protocol tests are all covered by tasks.

Known implementation constraint:
- Hardware behavior still requires manual verification with the STM32 device after the software smoke test passes.

Placeholder scan:
- This plan intentionally contains no `TBD`, `TODO`, `FIXME`, or vague implementation steps. Each code-producing step includes concrete file content.

Type consistency:
- `SerialWorker.frame_received` emits `(object, int)`, and `MainWindow.on_frame_received(self, data: object, sample_rate_hz: int)` consumes the same pair.
- `WaveformView.set_data(data_volts, sample_rate_hz)` is used consistently by `MainWindow`.
- `save_frame_csv(path, data_volts, sample_rate_hz)` is used consistently by `MainWindow`.
