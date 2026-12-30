"""Wire format of the RS-WFIREX4 and RS-WFIREXU: frames, CRC and IR waveforms.

A frame is ``0xAA``, a 2-byte big-endian payload length, the payload and a CRC-8
(polynomial 0x85, MSB first, initial value 0) over the payload only. The first
payload byte is the command.

An IR waveform is a sequence of bytes, each a duration in units of 0.1 ms, that
alternate between carrier on and carrier off, starting with on. A byte of 0xFF is
25.5 ms and keeps the current level, so the next byte extends the same interval;
any other byte, 0 included, ends the interval and flips the level. The device writes
learned waveforms in the same form, so a learned code can be sent back as is.

This module has no Home Assistant dependency so that it can be unit tested alone.
"""

from dataclasses import dataclass

FRAME_START = 0xAA

CMD_SEND = 0x11
CMD_LEARN = 0x12
CMD_SENSOR = 0x18

STATUS_OK = 0x00

# The payload length is 2 bytes, and a send command has 4 bytes before the waveform.
MAX_WAVE_SIZE = 0xFFFF - 4

WAVE_UNIT_US = 100
WAVE_CONTINUE = 0xFF


class Wfirex4Error(Exception):
    """Base class of the errors in a request to the device."""


class Wfirex4ProtocolError(Wfirex4Error):
    """Raised when a response from the device is malformed or reports a failure."""


class Wfirex4TooLongError(Wfirex4Error):
    """Raised for a waveform that does not fit in a frame."""


class Wfirex4RefusedError(Wfirex4ProtocolError):
    """Raised when the device answers a send command with a failure status."""


class Wfirex4NothingLearnedError(Wfirex4ProtocolError):
    """Raised when the device answers a learn command without a signal."""


@dataclass(frozen=True, slots=True)
class SensorReading:
    """Readings of the built-in sensors."""

    temperature: float  # °C
    humidity: float  # %
    light: int  # lx
    stability: int  # 0-255, scaled to %


def _crc8_table() -> list[int]:
    table = []
    for i in range(256):
        crc = i
        for _ in range(8):
            crc = ((crc << 1) ^ 0x85) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
        table.append(crc)
    return table


_CRC8_TABLE = _crc8_table()


def crc8(payload: bytes) -> int:
    """Return the CRC-8 the device expects over a frame payload."""
    crc = 0
    for byte in payload:
        crc = _CRC8_TABLE[crc ^ byte]
    return crc


def build_frame(payload: bytes) -> bytes:
    """Wrap a payload in a frame."""
    return (
        bytes([FRAME_START])
        + len(payload).to_bytes(2, "big")
        + payload
        + bytes([crc8(payload)])
    )


def frame_size(data: bytes) -> int | None:
    """Return the size of the frame that ``data`` starts with, if the header is in."""
    if len(data) < 3:
        return None
    return 3 + int.from_bytes(data[1:3], "big") + 1


def parse_frame(data: bytes, command: int) -> bytes:
    """Validate a response frame for ``command`` and return its payload."""
    size = frame_size(data)
    if data[:1] != bytes([FRAME_START]) or size is None or len(data) < size:
        raise Wfirex4ProtocolError(f"Incomplete response: {data.hex()}")
    payload = data[3 : size - 1]
    if crc8(payload) != data[size - 1]:
        raise Wfirex4ProtocolError(f"CRC mismatch in response: {data.hex()}")
    if payload[:1] != bytes([command]):
        raise Wfirex4ProtocolError(
            f"Response to command {payload[:1].hex()}, expected {command:02x}"
        )
    return payload


def build_send_frame(wave: bytes) -> bytes:
    """Return the frame that sends an IR waveform."""
    if len(wave) > MAX_WAVE_SIZE:
        raise Wfirex4TooLongError(f"Waveform of {len(wave)} bytes")
    return build_frame(bytes([CMD_SEND, 0x00]) + len(wave).to_bytes(2, "big") + wave)


def parse_send_response(data: bytes) -> None:
    """Raise unless the device accepted a send command."""
    payload = parse_frame(data, CMD_SEND)
    if payload[1:2] != bytes([STATUS_OK]):
        raise Wfirex4RefusedError(f"Send failed with status {payload[1:2].hex()}")


def parse_learn_response(data: bytes) -> bytes:
    """Return the waveform from a learn response.

    The payload is the command, a status byte, a reserved byte, a 2-byte waveform
    length and the waveform. A status other than 0 means nothing was learned; the
    device answers so when it times out or another command arrives meanwhile.
    """
    payload = parse_frame(data, CMD_LEARN)
    if payload[1:2] != bytes([STATUS_OK]):
        raise Wfirex4NothingLearnedError(
            f"Learning failed with status {payload[1:2].hex()}"
        )
    length = int.from_bytes(payload[3:5], "big")
    wave = payload[5 : 5 + length]
    if len(wave) != length:
        raise Wfirex4ProtocolError(
            f"Truncated waveform in learn response: {data.hex()}"
        )
    return wave


def parse_sensor_response(data: bytes) -> SensorReading:
    """Return the readings from a sensor response.

    The payload is the command, a reserved byte, the humidity and the temperature in
    units of 0.1, the illuminance in lx, each 2 bytes big-endian, and a stability
    byte. The RS-WFIREXU, which has no humidity or illuminance sensor, has sent 0
    for them.

    The stability is 0 after the device powers on and rises to 255 over time, as
    https://gcd.org/blog/2020/09/1357/ describes and the history of a device showed.

    The temperature is read as a signed number. That is an assumption: RATOC
    specifies 0-40 °C, and no response below 0 °C has been seen.
    """
    payload = parse_frame(data, CMD_SENSOR)
    if len(payload) < 9:
        raise Wfirex4ProtocolError(f"Short sensor response: {data.hex()}")
    return SensorReading(
        temperature=int.from_bytes(payload[4:6], "big", signed=True) / 10,
        humidity=int.from_bytes(payload[2:4], "big") / 10,
        light=int.from_bytes(payload[6:8], "big"),
        stability=round(payload[8] / 255 * 100),
    )


def timings_to_wave(timings: list[int]) -> bytes:
    """Convert signed microsecond timings to a waveform.

    Positive values are carrier on and negative values carrier off. Consecutive values
    of one sign are merged, since the waveform can only alternate. Leading and
    trailing off time is dropped: the waveform starts with the carrier on, and the
    device is idle after the last byte anyway. Each interval is rounded half up to
    0.1 ms, with a minimum of one unit so that no interval vanishes.
    """
    intervals: list[int] = []
    for timing in timings:
        _append_interval(intervals, timing)
    while intervals and intervals[0] < 0:
        intervals.pop(0)
    while intervals and intervals[-1] < 0:
        intervals.pop()

    wave = bytearray()
    for interval in intervals:
        units = max(1, (abs(interval) + WAVE_UNIT_US // 2) // WAVE_UNIT_US)
        wave += bytes([WAVE_CONTINUE]) * (units // WAVE_CONTINUE)
        wave.append(units % WAVE_CONTINUE)
    return bytes(wave)


def wave_to_timings(wave: bytes) -> list[int]:
    """Convert a waveform to signed microsecond timings.

    The inverse of :func:`timings_to_wave`. A zero-length interval is dropped and the
    intervals on either side of it, which share a level, are merged.
    """
    timings: list[int] = []
    is_on = True
    units = 0
    for byte in wave:
        units += byte
        if byte == WAVE_CONTINUE:
            continue
        _append_interval(
            timings, units * WAVE_UNIT_US if is_on else -units * WAVE_UNIT_US
        )
        units = 0
        is_on = not is_on
    # A waveform that ends in 0xFF ends in the middle of an interval.
    _append_interval(timings, units * WAVE_UNIT_US if is_on else -units * WAVE_UNIT_US)
    return timings


def _append_interval(timings: list[int], timing: int) -> None:
    if timing == 0:
        return
    if timings and (timings[-1] > 0) == (timing > 0):
        timings[-1] += timing
    else:
        timings.append(timing)
