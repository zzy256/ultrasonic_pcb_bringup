import numpy as np

from app.adc_protocol import FOOTER, HEADER, TOTAL_BYTES
from app.config import DEFAULT_SAMPLE_RATE_HZ
from app.serial_worker import SerialWorker


def _packet(payload: bytes) -> bytes:
    # 这个辅助函数只负责拼出“帧头 + 负载 + 帧尾”的完整包。
    assert len(payload) == TOTAL_BYTES
    return HEADER + payload + FOOTER


def test_文本与有效帧混排时能分别发出文本和帧():
    worker = SerialWorker()
    texts = []
    frames = []
    worker.text_received.connect(texts.append)
    worker.frame_received.connect(lambda data, rate: frames.append((data, rate)))

    payload = bytes(TOTAL_BYTES)
    worker._consume_stream(b"ready\n" + _packet(payload) + b"done\n")

    assert texts == ["ready", "done"]
    assert len(frames) == 1
    data, rate = frames[0]
    assert data.shape == (1000, 8)
    assert np.all(data == 0.0)
    assert rate == DEFAULT_SAMPLE_RATE_HZ


def test_二进制负载中的文本不会误触发日志也不会改采样率():
    worker = SerialWorker()
    texts = []
    frames = []
    worker.text_received.connect(texts.append)
    worker.frame_received.connect(lambda data, rate: frames.append((data, rate)))

    payload = bytearray(TOTAL_BYTES)
    payload[100:115] = b"rate=999999Hz\n!"
    worker._consume_stream(b"rate=123Hz\n" + _packet(bytes(payload)))

    assert texts == ["rate=123Hz"]
    assert len(frames) == 1
    assert frames[0][1] == 123
    assert worker._sample_rate_hz == 123


def test_跨两次流输入的文本行只发出一次():
    worker = SerialWorker()
    texts = []
    worker.text_received.connect(texts.append)

    worker._consume_stream(b"rate=20")
    worker._consume_stream(b"0000Hz\n")

    assert texts == ["rate=200000Hz"]
    assert worker._sample_rate_hz == 200000
