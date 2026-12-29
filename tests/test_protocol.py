"""Tests for the wire format and the waveforms of the device."""

import pytest
from hypothesis import given
from hypothesis import strategies as st
from infrared_protocols.commands.fujitsu_ac import FujitsuAcCommand, FujitsuAcMode

from custom_components.rs_wfirex4.protocol import (
    CMD_LEARN,
    CMD_SEND,
    CMD_SENSOR,
    SensorReading,
    Wfirex4ProtocolError,
    build_frame,
    build_send_frame,
    parse_frame,
    parse_learn_response,
    parse_sensor_response,
    timings_to_wave,
    wave_to_timings,
)

# Learn response captured from an RS-WFIREXU while a Fujitsu General remote resent
# its state: heat, 24 C, fan auto, power bit clear. The remote is an ARRY4-family one,
# which also sets the filter bit.
LEARNED_FUJITSU_HEAT_24 = bytes.fromhex(
    "aa01081200000103201104050404040c0404040c040404050405040d040d040504050405040d"
    "040d0405040504050405040504050405040504050405040504050405040d0405040504050405"
    "040504050405040d0405040504050405040d040d040d040d040d040d040c040d04050405040d"
    "04050405040504050405040504050405040d040d040504050405040504050405040504050405"
    "040d04050405040d040504050405040504050405040504050405040504050405040504050405"
    "0405040504050405040504050405040504050405040504050405040504050405040504050405"
    "040504050405040504050405040d0405040d0405040504050405040d04050405040d04050405"
    "04c9"
)

FUJITSU_HEAT_24 = FujitsuAcCommand(temperature=24, mode=FujitsuAcMode.HEAT, filter=True)

payloads = st.binary(min_size=1, max_size=300)
# Any bytes, with 0 and 0xFF, which the waveform format gives a meaning, made common.
waves = st.lists(
    st.one_of(st.integers(0, 255), st.just(0), st.just(0xFF)), min_size=1, max_size=600
).map(bytes)


@given(payloads, st.data())
def test_frame_with_a_changed_bit_is_rejected(payload, data):
    frame = bytearray(build_frame(payload))
    bit = data.draw(st.integers(3 * 8, len(frame) * 8 - 1))  # payload or CRC
    frame[bit // 8] ^= 1 << bit % 8

    with pytest.raises(Wfirex4ProtocolError):
        parse_frame(bytes(frame), payload[0])


@given(payloads, st.data())
def test_truncated_frame_is_rejected(payload, data):
    frame = build_frame(payload)

    with pytest.raises(Wfirex4ProtocolError):
        parse_frame(frame[: data.draw(st.integers(0, len(frame) - 1))], payload[0])


def test_response_to_another_command_is_rejected():
    with pytest.raises(Wfirex4ProtocolError):
        parse_frame(build_frame(bytes([CMD_SEND, 0])), CMD_LEARN)


@given(st.integers(1, 1000).flatmap(lambda n: st.binary(min_size=n, max_size=n)))
def test_send_frame_carries_a_waveform_of_any_length(wave):
    # Nothing captured from a device checks the send frame, so its bytes are
    # written out: the command, 0x00, the length and the waveform.
    payload = parse_frame(build_send_frame(wave), CMD_SEND)

    assert payload[1] == 0x00
    assert int.from_bytes(payload[2:4], "big") == len(wave)
    assert payload[4:] == wave


def learn_response(wave: bytes, length: int, status: int = 0) -> bytes:
    return build_frame(bytes([CMD_LEARN, status, 0]) + length.to_bytes(2, "big") + wave)


@given(waves, st.binary(max_size=8))
def test_learn_response_gives_the_waveform_of_its_length(wave, extra):
    assert parse_learn_response(learn_response(wave + extra, len(wave))) == wave


@given(waves, st.integers(1, 10))
def test_learn_response_shorter_than_its_length_is_rejected(wave, missing):
    with pytest.raises(Wfirex4ProtocolError):
        parse_learn_response(learn_response(wave, len(wave) + missing))


def levels(wave: bytes) -> list[bool]:
    """Return the carrier level of each 0.1 ms of a waveform, read byte by byte."""
    out: list[bool] = []
    on = True
    for byte in wave:
        out += [on] * byte
        if byte != 0xFF:
            on = not on
    return out


def timing_levels(timings: list[int]) -> list[bool]:
    return [t > 0 for t in timings for _ in range(abs(t) // 100)]


def trimmed(timings: list[int]) -> list[int]:
    """Return the timings without leading and trailing off time."""
    on = [i for i, t in enumerate(timings) if t > 0]
    return timings[on[0] : on[-1] + 1] if on else []


@given(waves)
def test_received_waveform_gives_the_level_of_each_unit(wave):
    timings = wave_to_timings(wave)

    assert timing_levels(timings) == levels(wave)
    assert all((a > 0) != (b > 0) for a, b in zip(timings, timings[1:], strict=False))


@given(waves)
def test_received_waveform_is_sent_back_as_the_same_signal(wave):
    timings = wave_to_timings(wave)

    assert wave_to_timings(timings_to_wave(timings)) == trimmed(timings)


# Intervals of any length, with ones shorter than half a unit made common.
@given(st.lists(st.one_of(st.integers(-200_000, 200_000), st.integers(-60, 60)), max_size=80))
def test_sent_timings_become_whole_units_of_their_intervals(timings):
    # Values of one sign make one interval, rounded half up to 0.1 ms and at least
    # one unit; off time before the first and after the last on time is dropped.
    intervals: list[int] = []
    for t in timings:
        if t and intervals and (intervals[-1] > 0) == (t > 0):
            intervals[-1] += t
        elif t:
            intervals.append(t)
    expected = [
        t > 0 for t in trimmed(intervals) for _ in range(max(1, (abs(t) + 50) // 100))
    ]

    assert levels(timings_to_wave(timings)) == expected


def test_learned_fujitsu_state_decodes_to_the_same_command():
    timings = wave_to_timings(parse_learn_response(LEARNED_FUJITSU_HEAT_24))

    decoded = FujitsuAcCommand.from_raw_timings(timings)

    assert decoded is not None
    assert decoded.data == FUJITSU_HEAT_24.data


def test_fujitsu_command_matches_the_learned_waveform_within_one_unit():
    learned = parse_learn_response(LEARNED_FUJITSU_HEAT_24)

    wave = timings_to_wave(FUJITSU_HEAT_24.get_raw_timings())

    assert len(wave) == len(learned)
    assert all(abs(a - b) <= 1 for a, b in zip(wave, learned, strict=True))


# Sensor responses captured from two RS-WFIREXU at 13.1 C and 28.1 C. The model has
# a temperature sensor only (https://iot.ratocsystems.com/support/rs-wfirexu/spec/),
# and sent 0 for the humidity and the illuminance.
SENSOR_RESPONSE_13_1 = bytes.fromhex("aa00091800000000830000ffb0")
SENSOR_RESPONSE_28_1 = bytes.fromhex("aa00091800000001190000ff87")


@pytest.mark.parametrize(
    ("data", "temperature"),
    [(SENSOR_RESPONSE_13_1, 13.1), (SENSOR_RESPONSE_28_1, 28.1)],
)
def test_captured_sensor_response_gives_its_temperature(data, temperature):
    assert parse_sensor_response(data) == SensorReading(
        temperature=temperature, humidity=0.0, light=0, stability=100
    )


@given(
    humidity=st.integers(0, 1000),
    temperature=st.integers(0, 400),
    light=st.integers(0, 0xFFFF),
    stability=st.integers(0, 255),
)
def test_sensor_response_gives_each_field(humidity, temperature, light, stability):
    payload = (
        bytes([CMD_SENSOR, 0])
        + humidity.to_bytes(2, "big")
        + temperature.to_bytes(2, "big")
        + light.to_bytes(2, "big")
        + bytes([stability])
    )

    assert parse_sensor_response(build_frame(payload)) == SensorReading(
        temperature=temperature / 10,
        humidity=humidity / 10,
        light=light,
        stability=round(stability / 255 * 100),
    )


def test_sensor_response_shorter_than_its_fields_is_rejected():
    with pytest.raises(Wfirex4ProtocolError):
        parse_sensor_response(build_frame(bytes.fromhex("1800" "0000" "0083")))
