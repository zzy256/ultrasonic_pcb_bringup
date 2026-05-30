from __future__ import annotations

from pathlib import Path

import numpy as np
from pyqtgraph.exporters import ImageExporter


def save_frame_csv(path: str | Path, data_volts: np.ndarray, sample_rate_hz: int) -> None:
    output = Path(path)
    sample_count, channel_count = data_volts.shape
    time_us = (
        np.arange(sample_count, dtype=np.float32) / float(sample_rate_hz) * 1_000_000.0
    )
    header = ["time_us"] + [f"ch{idx + 1}_mv" for idx in range(channel_count)]
    data_mv = data_volts * 1000.0
    table = np.column_stack([time_us, data_mv])
    np.savetxt(
        output,
        table,
        delimiter=",",
        header=",".join(header),
        comments="",
        fmt="%.6f",
    )


def save_waveform_png(path: str | Path, graphics_item: object) -> None:
    exporter = ImageExporter(graphics_item)
    exporter.export(str(path))
