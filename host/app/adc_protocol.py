from __future__ import annotations

import math
import struct

import numpy as np

from app.config import DEFAULT_CHANNELS, DEFAULT_FRAMES, DEFAULT_VREF

# 协议帧头和帧尾必须与 STM32 端保持完全一致，解析时不能随意改动。
HEADER = bytes([0xAA, 0x55])
FOOTER = bytes([0x55, 0xAA])
CHANNELS = DEFAULT_CHANNELS
FRAMES = DEFAULT_FRAMES
FRAME_BYTES = CHANNELS * 2
TOTAL_BYTES = FRAMES * FRAME_BYTES
PACKET_SIZE = len(HEADER) + TOTAL_BYTES + len(FOOTER)  # 完整传输帧字节数（帧头+负载+帧尾）


def code_to_voltage(raw_uint16: int, vref: float = DEFAULT_VREF) -> float:
    # STM32 端通常把采样值按 16 位有符号数打包进 uint16。
    # 这里先按小端无符号数读入，再按有符号位模式解释，最后换算成实际电压。
    signed = struct.unpack("<h", struct.pack("<H", raw_uint16))[0]
    return signed / 32768.0 * vref


def find_frame(buf: bytearray) -> tuple[bytes | None, bytearray]:
    # 在连续字节流中查找一帧完整 ADC 数据。
    # 返回值分成两部分：
    # 1. 找到的 frame 负载，找不到时为 None
    # 2. 需要保留的剩余缓冲区，供下次继续拼包
    start = buf.find(HEADER)
    if start == -1:
        # 没找到帧头时，只保留可能构成半个帧头的尾字节，避免跨包数据丢失。
        keep = bytearray()
        if buf.endswith(HEADER[:1]):
            keep.extend(HEADER[:1])
        return None, keep

    end = start + len(HEADER) + TOTAL_BYTES
    required = end + len(FOOTER)
    if len(buf) < required:
        # 数据量还不够一整帧，保留从帧头开始的内容，等待下一次读取补齐。
        return None, buf[start:]

    if buf[end:required] == FOOTER:
        # 帧头、负载、帧尾都匹配，返回纯负载给上层解析。
        frame = bytes(buf[start + len(HEADER) : end])
        return frame, bytearray(buf[required:])

    # 当前候选帧被破坏时，向后继续寻找下一个帧头，避免被坏数据卡住。
    next_start = buf.find(HEADER, start + 1)
    if next_start != -1:
        return None, bytearray(buf[next_start:])

    # 仍然没有找到可用帧头，只保留可能的半个帧头。
    keep = bytearray()
    tail = buf[start + 1 :]
    if tail.endswith(HEADER[:1]):
        keep.extend(HEADER[:1])
    return None, keep


def parse_frame(frame_bytes: bytes, vref: float = DEFAULT_VREF) -> np.ndarray:
    if len(frame_bytes) != TOTAL_BYTES:
        raise ValueError(f"帧长度应为 {TOTAL_BYTES} 字节，实际收到 {len(frame_bytes)} 字节")

    # 先按小端无符号 16 位数组读入，再按有符号模式解释，最后换算成电压值。
    raw = np.frombuffer(frame_bytes, dtype="<u2").reshape(FRAMES, CHANNELS)
    signed = raw.astype(np.uint16).view(np.int16).astype(np.float32)
    return signed / 32768.0 * float(vref)


def frame_statistics(data_volts: np.ndarray) -> list[dict[str, float | int]]:
    # 统计结果统一换算成 mV，便于直接在界面表格里展示。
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


def build_synthetic_frame(
    sample_rate_hz: int = 200_000, vref: float = DEFAULT_VREF
) -> bytes:
    # 这个函数只用于测试或无硬件时的模拟数据，不参与真实串口收发。
    del sample_rate_hz
    t = np.linspace(0, 1, FRAMES, endpoint=False, dtype=np.float32)
    signals = []
    for ch in range(CHANNELS):
        amplitude = 0.2 + ch * 0.05
        signal = amplitude * np.sin(2 * math.pi * (ch + 1) * t)
        signals.append(signal)
    volts = np.stack(signals, axis=1)
    clipped = np.clip(volts / float(vref), -1.0, 0.999969)
    signed = (clipped * 32768.0).astype("<i2")
    payload = signed.astype("<i2").tobytes()
    return HEADER + payload + FOOTER
