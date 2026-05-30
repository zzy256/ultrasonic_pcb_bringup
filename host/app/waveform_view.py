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

        # 8 通道使用固定配色，便于在不同采样帧之间快速辨认。
        colors = [
            "#d62728",
            "#1f77b4",
            "#2ca02c",
            "#ff7f0e",
            "#9467bd",
            "#17becf",
            "#8c564b",
            "#7f7f7f",
        ]
        for index in range(DEFAULT_CHANNELS):
            plot = self._graphics.addPlot(row=index, col=0)
            plot.showGrid(x=True, y=True, alpha=0.25)
            plot.setLabel("left", f"通道{index + 1}", units="mV")
            if index == DEFAULT_CHANNELS - 1:
                # 把单位直接写进文本，避免 pyqtgraph 的自动 SI 前缀把 us 换算成 ms
                plot.setLabel("bottom", "时间 (µs)")
            curve = plot.plot([], [], pen=pg.mkPen(colors[index % len(colors)], width=1.2))
            self._plots.append(plot)
            self._curves.append(curve)

    def set_data(self, data_volts: np.ndarray, sample_rate_hz: int) -> None:
        if data_volts.ndim != 2:
            raise ValueError("波形数据必须是二维数组")
        if sample_rate_hz <= 0:
            raise ValueError("采样率必须大于 0")
        sample_count, channel_count = data_volts.shape
        if sample_count == 0:
            self.clear()
            return

        # 横坐标直接换算成微秒，和 ADC 采样率保持对应关系。
        x_us = (
            np.arange(sample_count, dtype=np.float32)
            / float(sample_rate_hz)
            * 1_000_000.0
        )
        data_mv = data_volts * 1000.0

        plotted_channels = min(channel_count, len(self._curves))
        for index in range(plotted_channels):
            y = data_mv[:, index]
            self._curves[index].setData(x_us, y)
            finite_y = y[np.isfinite(y)]
            if finite_y.size == 0:
                self._plots[index].setYRange(-5.0, 5.0, padding=0)
                continue

            # 根据当前数据的均值和峰值动态设置 y 轴范围，避免曲线被过度压缩。
            mean_val = float(np.mean(finite_y))
            peak = max(
                float(np.max(finite_y) - mean_val),
                float(mean_val - np.min(finite_y)),
            )
            margin = max(peak * 1.3, 5.0)
            self._plots[index].setYRange(mean_val - margin, mean_val + margin, padding=0)

        # 如果当前数据通道数少于界面固定通道数，把多余曲线清空，避免显示旧数据。
        for index in range(plotted_channels, len(self._curves)):
            self._curves[index].setData([], [])

    def clear(self) -> None:
        # 清空所有曲线，但保留绘图结构，避免重新创建控件带来的闪烁。
        for curve in self._curves:
            curve.setData([], [])

    def graphics_scene(self) -> pg.GraphicsScene:
        return self._graphics.scene()
