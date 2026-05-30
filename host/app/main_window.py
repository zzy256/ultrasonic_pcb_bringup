from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
from PyQt6.QtCore import QMetaObject, QThread, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QAbstractItemView,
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
    QHeaderView,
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
    # 主窗口只负责界面和交互编排，串口读写放在独立 worker 线程里，避免阻塞 UI。
    open_requested = pyqtSignal(str, int)
    close_requested = pyqtSignal()
    send_text_requested = pyqtSignal(str)
    trigger_requested = pyqtSignal()

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("STM32 串口工具")
        self.resize(1400, 900)

        self._latest_frame: np.ndarray | None = None
        self._latest_rate = DEFAULT_SAMPLE_RATE_HZ
        self._connected: bool = False

        # 串口逻辑单独放入线程，GUI 线程只接收信号并更新界面。
        self._worker_thread = QThread(self)
        self._worker = SerialWorker()
        self._worker.moveToThread(self._worker_thread)
        self._worker_thread.start()

        self._build_ui()
        self._connect_signals()
        self.refresh_ports()
        self._set_connected(False)

    def closeEvent(self, event) -> None:  # noqa: N802
        # 同步等待 worker 线程内执行 close_port，避免 quit() 抢在槽前导致串口未优雅关闭。
        if self._worker_thread.isRunning():
            QMetaObject.invokeMethod(
                self._worker,
                "close_port",
                Qt.ConnectionType.BlockingQueuedConnection,
            )
        self._worker_thread.quit()
        self._worker_thread.wait(1500)
        super().closeEvent(event)

    def _build_ui(self) -> None:
        root = QWidget()
        layout = QVBoxLayout(root)

        # 顶部工具栏负责串口连接、触发采样和导出操作。
        toolbar = QHBoxLayout()
        self.port_combo = QComboBox()
        self.port_combo.setEditable(True)
        self.port_combo.setMinimumWidth(120)
        self.baud_combo = QComboBox()
        self.baud_combo.setEditable(True)
        self.baud_combo.addItems(["9600", "57600", "115200", "230400", "460800", "921600"])
        self.baud_combo.setCurrentText(str(DEFAULT_BAUDRATE))

        self.refresh_button = QPushButton("刷新端口")
        self.connect_button = QPushButton("连接")
        self.trigger_button = QPushButton("触发 s")
        self.save_csv_button = QPushButton("保存 CSV")
        self.save_png_button = QPushButton("保存 PNG")
        self.status_label = QLabel("未连接")

        for widget in (
            QLabel("串口"),
            self.port_combo,
            QLabel("波特率"),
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

        # 右侧区域放日志和最新一帧统计，方便调试时同时观察文本和波形。
        side = QWidget()
        side_layout = QVBoxLayout(side)

        self.log_edit = QPlainTextEdit()
        self.log_edit.setReadOnly(True)
        self.log_edit.setMaximumBlockCount(2000)
        side_layout.addWidget(self._wrap_group("串口日志", self.log_edit))

        self.stats_table = QTableWidget(8, 5)
        self.stats_table.setHorizontalHeaderLabels(["通道", "最小值(mV)", "最大值(mV)", "均值(mV)", "峰峰值(mV)"])
        self.stats_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.stats_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.stats_table.verticalHeader().setVisible(False)
        self.stats_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        side_layout.addWidget(self._wrap_group("最近一帧", self.stats_table))

        splitter.addWidget(side)
        splitter.setSizes([950, 450])
        layout.addWidget(splitter, 1)

        bottom = QGridLayout()
        self.command_input = QLineEdit()
        self.command_input.setPlaceholderText("输入命令")
        self.send_button = QPushButton("发送")
        self.quick_trigger_button = QPushButton("s")
        bottom.addWidget(QLabel("命令"), 0, 0)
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
        # UI 按钮只发信号，不直接碰串口对象。
        self.refresh_button.clicked.connect(self.refresh_ports)
        self.connect_button.clicked.connect(self.toggle_connection)
        self.trigger_button.clicked.connect(self.trigger_requested.emit)
        self.quick_trigger_button.clicked.connect(self.trigger_requested.emit)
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
        if self._connected:
            self.close_requested.emit()
            return
        port = self.port_combo.currentText().strip()
        if not port:
            QMessageBox.warning(self, "串口设置", "请选择或输入串口号。")
            return
        try:
            baudrate = int(self.baud_combo.currentText())
        except ValueError:
            QMessageBox.warning(self, "波特率", "波特率必须是整数。")
            return
        self.open_requested.emit(port, baudrate)

    def send_command(self) -> None:
        text = self.command_input.text().strip()
        if text:
            self.send_text_requested.emit(text)
            self.append_log(f"[TX] {text!r}")
            self.command_input.clear()

    def on_connected(self, label: str) -> None:
        self._set_connected(True)
        self.status_label.setText(label)
        self.append_log(f"[INFO] 已连接：{label}")

    def _set_connected(self, connected: bool) -> None:
        self._connected = connected
        self.connect_button.setText("断开" if connected else "连接")
        if not connected:
            self.status_label.setText("未连接")

    def on_frame_received(self, data: object, sample_rate_hz: int) -> None:
        # 一帧数据到达后，依次更新缓存、波形图、统计表和日志。
        frame = np.asarray(data, dtype=np.float32)
        self._latest_frame = frame
        self._latest_rate = sample_rate_hz
        self.waveform.set_data(frame, sample_rate_hz)
        self._update_stats(frame)
        self.append_log(
            f"[FRAME] {frame.shape[0]} 点 × {frame.shape[1]} 通道，采样率={sample_rate_hz}Hz"
        )

    def _update_stats(self, frame: np.ndarray) -> None:
        # 统计表按通道写入固定 5 列，保持列结构稳定，便于窗口缩放。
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
                cell = QTableWidgetItem(str(value))
                cell.setTextAlignment(int(Qt.AlignmentFlag.AlignCenter))
                self.stats_table.setItem(row, col, cell)

    def append_log(self, message: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        self.log_edit.appendPlainText(f"{stamp} {message}")

    def save_csv(self) -> None:
        if self._latest_frame is None:
            QMessageBox.information(self, "保存 CSV", "当前没有可保存的采集帧。")
            return
        # CSV 导出保留整帧数据和采样率，便于后续离线分析。
        path, _ = QFileDialog.getSaveFileName(self, "保存 CSV", "capture.csv", "CSV 文件 (*.csv)")
        if path:
            save_frame_csv(path, self._latest_frame, self._latest_rate)
            self.append_log(f"[SAVE] CSV {Path(path)}")

    def save_png(self) -> None:
        if self._latest_frame is None:
            QMessageBox.information(self, "保存 PNG", "当前没有可保存的采集帧。")
            return
        # PNG 导出直接抓当前波形场景，用于快速留档和问题回放。
        path, _ = QFileDialog.getSaveFileName(self, "保存 PNG", "waveform.png", "PNG 文件 (*.png)")
        if path:
            save_waveform_png(path, self.waveform.graphics_scene())
            self.append_log(f"[SAVE] PNG {Path(path)}")
