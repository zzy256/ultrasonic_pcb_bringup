from __future__ import annotations

import re

import serial
import serial.tools.list_ports
from PyQt6.QtCore import QObject, QTimer, pyqtSignal, pyqtSlot

from app.adc_protocol import HEADER, PACKET_SIZE, find_frame, parse_frame
from app.config import DEFAULT_SAMPLE_RATE_HZ, READ_CHUNK_SIZE

# 用来从 STM32 的文本日志中提取采样率信息。
RATE_RE = re.compile(r"rate=(\d+)Hz")


def list_serial_ports() -> list[str]:
    # 直接返回系统可见的串口设备名，供界面下拉框刷新使用。
    return [port.device for port in serial.tools.list_ports.comports()]


class SerialWorker(QObject):
    # 这些信号全部跨线程发送到主窗口，避免串口线程直接操作 UI。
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
        # 打开串口前先关闭旧连接，避免重复占用端口。
        if self._serial and self._serial.is_open:
            self.close_port()
        try:
            self._serial = serial.Serial(port, baudrate, timeout=0)
            self._buffer.clear()
            self._text_buffer.clear()
            self._sample_rate_hz = DEFAULT_SAMPLE_RATE_HZ
            self._timer.start()
            self.connected.emit(f"{port}，{baudrate} 波特")
            self.status.emit("串口已打开")
        except Exception as exc:
            self._serial = None
            self.error.emit(f"打开串口失败：{exc}")

    @pyqtSlot()
    def close_port(self) -> None:
        # 停止轮询后再关串口，避免关闭过程中继续读写。
        self._timer.stop()
        if self._serial:
            try:
                if self._serial.is_open:
                    self._serial.close()
            except Exception as exc:
                self.error.emit(f"关闭串口失败：{exc}")
        self._serial = None
        self.disconnected.emit()
        self.status.emit("串口已关闭")

    @pyqtSlot(str)
    def send_text(self, text: str) -> None:
        if not self._serial or not self._serial.is_open:
            self.error.emit("串口尚未打开")
            return
        try:
            self._serial.write(text.encode("ascii", errors="ignore"))
            self.status.emit(f"发送：{text!r}")
        except Exception as exc:
            self.error.emit(f"发送失败：{exc}")

    @pyqtSlot()
    def send_trigger(self) -> None:
        # 触发采样是这个工具的核心动作，默认只发协议约定的 s 命令。
        self.send_text("s")

    def _read_available(self) -> None:
        if not self._serial or not self._serial.is_open:
            return
        try:
            # 串口流是异步到达的，读取时按“已有缓存和最小块大小”折中取值。
            waiting = getattr(self._serial, "in_waiting", 0) or 0
            read_size = min(max(READ_CHUNK_SIZE, waiting), 65536)
            chunk = self._serial.read(read_size)
        except Exception as exc:
            self.error.emit(f"读取失败：{exc}")
            self.close_port()
            return

        if not chunk:
            return

        self._consume_stream(chunk)

    def _consume_stream(self, chunk: bytes) -> None:
        # 把新到的数据并入缓冲区后，按”文本 + 二进制帧”两类内容拆分。
        # 帧的查找与校验委托给 adc_protocol.find_frame，避免与测试用版本逻辑发散。
        self._buffer.extend(chunk)

        while True:
            start = self._buffer.find(HEADER)
            if start == -1:
                self._consume_buffer_as_text()
                return

            if start > 0:
                # 帧头前面的内容视为文本日志，优先送到日志窗口。
                self._consume_text(bytes(self._buffer[:start]))
                del self._buffer[:start]
                continue

            if len(self._buffer) < PACKET_SIZE:
                # 只有帧头但还不够完整一帧，等下一轮继续补齐。
                return

            # HEADER 在 buf[0] 且长度足够；用 find_frame 校验 FOOTER 并提取
            frame, remaining = find_frame(self._buffer)
            self._buffer = remaining
            if frame is None:
                # FOOTER 不对：find_frame 已把缓冲推进到下一个 HEADER（或清空）
                continue

            try:
                data = parse_frame(frame)
            except ValueError as exc:
                self.error.emit(str(exc))
                continue
            self.frame_received.emit(data, self._sample_rate_hz)

    def _consume_buffer_as_text(self) -> None:
        # 如果缓存里完全没有帧头，就把可打印部分按文本交给日志通道。
        keep_partial_header = self._buffer.endswith(HEADER[:1])
        text_end = len(self._buffer) - 1 if keep_partial_header else len(self._buffer)
        if text_end > 0:
            self._consume_text(bytes(self._buffer[:text_end]))
        del self._buffer[:text_end]

    def _consume_text(self, chunk: bytes) -> None:
        # 文本日志按行组装，遇到换行就发给 UI。
        for byte in chunk:
            if byte in (10, 13):
                if self._text_buffer:
                    line = self._text_buffer.decode("ascii", errors="ignore").strip()
                    self._text_buffer.clear()
                    if line and all(32 <= ord(ch) < 127 for ch in line):
                        # 如果日志里带有 rate=xxxHz，就顺手更新本地采样率。
                        match = RATE_RE.search(line)
                        if match:
                            self._sample_rate_hz = int(match.group(1))
                        self.text_received.emit(line)
            elif 32 <= byte < 127:
                self._text_buffer.append(byte)
            elif len(self._text_buffer) > 0:
                # 一旦文本里混入不可打印字节，就认为这一段不是日志，清空重来。
                self._text_buffer.clear()
