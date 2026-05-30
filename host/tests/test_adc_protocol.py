import struct

import numpy as np
import pytest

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


EXPECTED_PAYLOAD_LENGTH = 16000


def test_协议常量固定():
    # 协议常量必须和 STM32 端保持一致，不能因为重构而漂移。
    assert HEADER == b"\xAA\x55"
    assert FOOTER == b"\x55\xAA"
    assert CHANNELS == 8
    assert FRAMES == 1000
    assert FRAMES * CHANNELS * 2 == EXPECTED_PAYLOAD_LENGTH


def test_代码值按有符号小端电压解释():
    # 这组值覆盖 0、正半幅、负半幅和中间值四种典型情况。
    assert code_to_voltage(0x0000) == 0.0
    assert code_to_voltage(0x4000) == 2.5
    assert code_to_voltage(0x8000) == -5.0
    assert code_to_voltage(0xC000) == -2.5


def test_半包帧返回空并保留原缓冲():
    partial = bytearray(HEADER + b"\x00\x01")
    frame, remainder = find_frame(partial)
    assert frame is None
    assert remainder == partial


def test_完整帧可提取且保留尾部数据():
    payload = bytes(EXPECTED_PAYLOAD_LENGTH)
    trailing = b"abc"
    frame, remainder = find_frame(bytearray(b"noise" + HEADER + payload + FOOTER + trailing))
    assert frame == payload
    assert remainder == bytearray(trailing)


def test_坏帧尾对齐后可在下一次调用中恢复():
    # 先放一个坏帧，再接一个好帧，验证解析器不会被损坏数据卡死。
    bad_payload = bytes((i % 255) + 1 for i in range(EXPECTED_PAYLOAD_LENGTH))
    good_payload = bytes(((i * 7) % 255) + 1 for i in range(EXPECTED_PAYLOAD_LENGTH))
    bad = HEADER + bad_payload + b"\x00\x00"
    good = HEADER + good_payload + FOOTER

    frame, remainder = find_frame(bytearray(bad + good))
    assert frame is None
    assert remainder == bytearray(good)

    frame, remainder = find_frame(remainder)
    assert frame == good_payload
    assert remainder == bytearray()


def test_能先取出第一帧并保留第二帧():
    first_payload = bytes((i % 255) + 1 for i in range(EXPECTED_PAYLOAD_LENGTH))
    second_payload = bytes(((i * 5) % 255) + 1 for i in range(EXPECTED_PAYLOAD_LENGTH))
    first_packet = HEADER + first_payload + FOOTER
    second_packet = HEADER + second_payload + FOOTER

    frame, remainder = find_frame(bytearray(first_packet + second_packet))
    assert frame == first_payload
    assert remainder == bytearray(second_packet)


def test_parse_frame_returns_volts_array():
    # 交替放入 +2.5V 和 -2.5V（±5V 量程下 0x4000/0xC000 的电压），验证形状、类型和数值。
    values = []
    for i in range(FRAMES):
        for ch in range(CHANNELS):
            raw = 0x4000 if ch % 2 == 0 else 0xC000
            values.append(struct.pack("<H", raw))
    frame = b"".join(values)
    parsed = parse_frame(frame)
    assert parsed.shape == (FRAMES, CHANNELS)
    assert parsed.dtype == np.float32
    assert parsed[0, 0] == 2.5
    assert parsed[0, 1] == -2.5


def test_parse_frame_rejects_short_payload():
    with pytest.raises(ValueError):
        parse_frame(bytes(EXPECTED_PAYLOAD_LENGTH - 2))


def test_parse_frame_rejects_long_payload():
    with pytest.raises(ValueError):
        parse_frame(bytes(EXPECTED_PAYLOAD_LENGTH + 2))


def test_合成帧可被解析且数值范围受限():
    packet = build_synthetic_frame(sample_rate_hz=200_000)
    assert len(packet) == len(HEADER) + EXPECTED_PAYLOAD_LENGTH + len(FOOTER)
    assert packet.startswith(HEADER)
    assert packet.endswith(FOOTER)

    frame, remainder = find_frame(bytearray(packet))
    assert remainder == bytearray()
    assert len(frame) == EXPECTED_PAYLOAD_LENGTH

    parsed = parse_frame(frame)
    assert parsed.shape == (FRAMES, CHANNELS)
    assert np.isfinite(parsed).all()
    assert parsed.min() >= -10.0
    assert parsed.max() < 10.0


def test_统计结果使用毫伏():
    data = np.array([[0.001, -0.002], [0.003, 0.004]], dtype=np.float32)
    stats = frame_statistics(data)
    assert stats[0]["channel"] == 1
    assert stats[0]["min_mv"] == 1.0
    assert stats[0]["max_mv"] == 3.0
    assert stats[0]["mean_mv"] == 2.0
    assert stats[0]["ptp_mv"] == 2.0
    assert stats[1]["channel"] == 2
    assert stats[1]["min_mv"] == -2.0
    assert stats[1]["max_mv"] == 4.0
    assert stats[1]["mean_mv"] == 1.0
    assert stats[1]["ptp_mv"] == 6.0
