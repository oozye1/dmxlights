from dmxlights.sender import FakeDriver, FrameBuffer, frame_for_wire, run_sender


class CountingStop:
    """Stop flag that reports set after `n` checks."""

    def __init__(self, n: int):
        self.n = n

    def is_set(self) -> bool:
        self.n -= 1
        return self.n < 0


NINE = b"\x09" * 512


def test_never_written_buffer_sends_zeros():
    assert frame_for_wire(FrameBuffer(), now=0.0, channels_used=30) == bytes(30)


def test_stale_buffer_sends_zeros():
    buf = FrameBuffer()
    buf.write(NINE, now=0.0)
    assert frame_for_wire(buf, now=5.0, channels_used=30) == bytes(30)


def test_fresh_buffer_truncated_to_channels_used():
    buf = FrameBuffer()
    buf.write(NINE, now=0.0)
    assert frame_for_wire(buf, now=0.1, channels_used=30) == b"\x09" * 30


def test_first_and_last_frames_are_zero():
    buf = FrameBuffer()
    buf.write(NINE, now=0.0)
    d = FakeDriver()
    run_sender(buf, 30, lambda: d, CountingStop(5), clock=lambda: 0.0, sleep=lambda s: None)
    assert d.frames[0] == bytes(30)
    assert d.frames[-1] == bytes(30)
    assert b"\x09" * 30 in d.frames


def test_reconnect_after_send_error_sends_zeros_first_and_counts():
    buf = FrameBuffer()
    buf.write(NINE, now=0.0)
    d = FakeDriver(fail_on_send={3})
    run_sender(buf, 30, lambda: d, CountingStop(6), clock=lambda: 0.0, sleep=lambda s: None)
    assert buf.reconnects == 1
    assert d.frames[1] == b"\x09" * 30      # normal frame before the failure
    assert d.frames[2] == bytes(30)         # first frame after reconnect is zeros


def test_factory_failure_does_not_crash_and_retries():
    buf = FrameBuffer()
    calls = {"n": 0}
    d = FakeDriver()

    def factory():
        calls["n"] += 1
        if calls["n"] < 3:
            raise OSError("no adapter")
        return d

    run_sender(buf, 30, factory, CountingStop(6), clock=lambda: 0.0, sleep=lambda s: None)
    assert calls["n"] >= 3 and d.frames


def test_probe_without_driver_raises_clear_error_not_import_error():
    import pytest

    from dmxlights.sender import AdapterUnavailable, probe_adapters

    try:
        result = probe_adapters()
    except AdapterUnavailable as e:
        assert "D2XX" in str(e) or "FTDI" in str(e)
    else:
        assert isinstance(result, list)  # driver installed on this machine
