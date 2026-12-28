"""Tests for the RS-WFIREX4 wire format."""

import pytest
from infrared_protocols.commands.fujitsu_ac import FujitsuAcCommand, FujitsuAcMode
from infrared_protocols.commands.panasonic_ac import PanasonicAcCommand, PanasonicAcMode
from rs_wfirex4.protocol import (
    SensorReading,
    Wfirex4NothingLearnedError,
    Wfirex4ProtocolError,
    build_frame,
    build_send_frame,
    code_to_wave,
    parse_learn_response,
    parse_send_response,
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


def test_request_frames_match_the_known_constants():
    assert build_frame(b"\x18") == bytes.fromhex("aa00011850")
    assert build_frame(b"\x12") == bytes.fromhex("aa0001126c")


def test_send_frame_carries_the_waveform_length():
    assert build_send_frame(bytes([32, 17, 4])) == build_frame(
        bytes.fromhex("11000003201104")
    )


def test_send_response_success_is_accepted():
    parse_send_response(bytes.fromhex("aa00021100d1"))


def test_send_response_with_bad_crc_is_rejected():
    with pytest.raises(Wfirex4ProtocolError):
        parse_send_response(bytes.fromhex("aa00021100d2"))


def test_learn_response_yields_the_waveform_without_the_crc():
    wave = parse_learn_response(LEARNED_FUJITSU_HEAT_24)

    assert len(wave) == 259
    assert wave[:2] == bytes([0x20, 0x11])
    assert wave[-1] == 0x04


def test_failed_learning_is_rejected():
    with pytest.raises(Wfirex4NothingLearnedError, match="status 07"):
        parse_learn_response(bytes.fromhex("aa000512070000005b"))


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


@pytest.mark.parametrize(
    "command",
    [
        FUJITSU_HEAT_24,
        FujitsuAcCommand(temperature=25, mode=FujitsuAcMode.HEAT, power=True),
    ],
)
def test_fujitsu_commands_survive_the_conversion(command):
    timings = wave_to_timings(timings_to_wave(command.get_raw_timings()))

    decoded = type(command).from_raw_timings(timings)

    assert decoded is not None
    assert decoded.data == command.data


def test_panasonic_command_keeps_its_two_frames_and_gap():
    command = PanasonicAcCommand(temperature=24, mode=PanasonicAcMode.HEAT)
    timings = command.get_raw_timings()

    converted = wave_to_timings(timings_to_wave(timings))

    expected = [round(t / 100) * 100 for t in timings]
    while expected[-1] < 0:
        expected.pop()
    assert converted == expected


@pytest.mark.parametrize(
    ("timings", "wave"),
    [
        # Intervals are rounded half up to 0.1 ms, with a minimum of one unit.
        ([450, -449, 30], [5, 4, 1]),
        # Values of one sign are merged; zero-length values are ignored.
        ([400, 0, 400, -400, -400, 400], [8, 8, 4]),
        # Leading and trailing off time is dropped.
        ([-1000, 400, -400, 400, -8000], [4, 4, 4]),
        # 0xFF is 25.5 ms that continues into the next byte.
        ([400, -50000, 400], [4, 0xFF, 245, 4]),
        ([400, -51000, 400], [4, 0xFF, 0xFF, 0, 4]),
        ([400, -25500, 400], [4, 0xFF, 0, 4]),
        ([400, -25400, 400], [4, 254, 4]),
        ([30000, -400, 400], [0xFF, 45, 4, 4]),
    ],
)
def test_timings_to_wave(timings, wave):
    assert timings_to_wave(timings) == bytes(wave)


@pytest.mark.parametrize(
    ("wave", "timings"),
    [
        ([4, 4, 4], [400, -400, 400]),
        # A long gap as the device learns it.
        ([4, 0xFF, 0xFF, 0xFF, 220, 31], [400, -98500, 3100]),
        # A zero-length interval joins its neighbours.
        ([4, 254, 0, 246, 4], [400, -50000, 400]),
    ],
)
def test_wave_to_timings(wave, timings):
    assert wave_to_timings(bytes(wave)) == timings


# Sensor responses captured from two RS-WFIREXU, which have no humidity or light
# sensor, at 13.1 C and 28.1 C.
SENSOR_RESPONSE_13_1 = bytes.fromhex("aa00091800000000830000ffb0")
SENSOR_RESPONSE_28_1 = bytes.fromhex("aa00091800000001190000ff87")


@pytest.mark.parametrize(
    ("data", "reading"),
    [
        (
            SENSOR_RESPONSE_13_1,
            SensorReading(temperature=13.1, humidity=0.0, light=0, reliability=100),
        ),
        (
            SENSOR_RESPONSE_28_1,
            SensorReading(temperature=28.1, humidity=0.0, light=0, reliability=100),
        ),
        (
            # 45.6 %, 22.4 C, 120 lx, reliability 204 of 255
            build_frame(bytes.fromhex("1800" "01c8" "00e0" "0078" "cc")),
            SensorReading(temperature=22.4, humidity=45.6, light=120, reliability=80),
        ),
    ],
)
def test_sensor_response_yields_the_readings(data, reading):
    assert parse_sensor_response(data) == reading


@pytest.mark.parametrize(
    "data",
    [
        b"",
        bytes.fromhex("aa0001"),
        bytes(13),
        SENSOR_RESPONSE_13_1[:-1] + b"\x00",
        build_frame(bytes.fromhex("1100" "0000" "0083" "0000" "ff")),
        build_frame(bytes.fromhex("1800" "0000" "0083")),
    ],
)
def test_malformed_sensor_response_is_rejected(data):
    with pytest.raises(Wfirex4ProtocolError):
        parse_sensor_response(data)


@pytest.mark.parametrize(
    ("code", "wave"),
    [
        ("b64:IBEE", bytes([32, 17, 4])),
        # The padding of base64 may be left out.
        ("b64:IBE", bytes([32, 17])),
        ("20110404" * 4, bytes([32, 17, 4, 4] * 4)),
    ],
)
def test_code_yields_its_waveform(code, wave):
    assert code_to_wave(code) == wave


@pytest.mark.parametrize(
    "name",
    [
        "Power",
        # Hex digits shorter than 32, or in upper case, are a command name.
        "20110404",
        "20110404" * 3 + "2011040A",
    ],
)
def test_command_name_is_not_a_code(name):
    assert code_to_wave(name) is None


@pytest.mark.parametrize("code", ["b64:I", "2011040" * 5])
def test_malformed_code_is_rejected(code):
    with pytest.raises(ValueError):
        code_to_wave(code)
