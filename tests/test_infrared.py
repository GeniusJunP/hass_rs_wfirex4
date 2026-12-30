"""Tests for the infrared emitter, the receiver and the listen switch."""

import asyncio
import logging
from datetime import timedelta

import pytest
from homeassistant.components.infrared import (
    InfraredReceivedSignal,
    async_send_command,
    async_subscribe_receiver,
)
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from infrared_protocols.commands import Command
from infrared_protocols.commands.fujitsu_ac import FujitsuAcCommand, FujitsuAcMode
from infrared_protocols.commands.nec import NECCommand

from custom_components.rs_wfirex4.protocol import (
    MAX_WAVE_SIZE,
    timings_to_wave,
    wave_to_timings,
)

from .common import NOT_RESPONDING, REFUSED, MockDevice, mock_entry, setup_entry

EMITTER = "infrared.test_infrared"
RECEIVER = "infrared.test_infrared_receiver"
SWITCH = "switch.test_listen"
WAVE = bytes([90, 45, 6, 6, 6, 17])


class RawCommand(Command):
    """A command of fixed timings on a given carrier."""

    def __init__(self, modulation: int, timings: tuple[int, ...] = (9000, -4500, 560)) -> None:
        super().__init__(modulation=modulation)
        self._timings = timings

    def get_raw_timings(self) -> list[int]:
        return list(self._timings)


@pytest.fixture
async def entry(hass: HomeAssistant, mock_device: MockDevice):
    return await setup_entry(hass, mock_entry())


async def turn(hass: HomeAssistant, service: str) -> None:
    await hass.services.async_call("switch", service, {"entity_id": SWITCH}, blocking=True)


async def settle(hass: HomeAssistant) -> None:
    await hass.async_block_till_done(wait_background_tasks=True)


def capturing(hass: HomeAssistant) -> bool:
    return hass.states.get(RECEIVER).attributes["capturing"]


def own_logs(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.name.startswith("custom_components")]


@pytest.mark.parametrize(
    "command",
    [
        NECCommand(address=0x04, command=0x08),
        # Its waveform is longer than 255 bytes.
        FujitsuAcCommand(temperature=24, mode=FujitsuAcMode.HEAT),
    ],
)
async def test_emitter_sends_the_timings_of_a_command(
    hass: HomeAssistant, mock_device: MockDevice, entry, command
) -> None:
    await async_send_command(hass, EMITTER, command)

    assert mock_device.waves == [timings_to_wave(command.get_raw_timings())]


@pytest.mark.parametrize(
    ("modulation", "sent"),
    [(36000, True), (38000, True), (40000, True), (35999, False), (40001, False), (56000, False)],
)
async def test_emitter_sends_only_carriers_near_its_38_khz(
    hass: HomeAssistant, mock_device: MockDevice, entry, modulation, sent
) -> None:
    if sent:
        await async_send_command(hass, EMITTER, RawCommand(modulation))
    else:
        with pytest.raises(HomeAssistantError):
            await async_send_command(hass, EMITTER, RawCommand(modulation))

    assert len(mock_device.waves) == sent


@pytest.mark.parametrize(("size", "sent"), [(MAX_WAVE_SIZE, True), (MAX_WAVE_SIZE + 1, False)])
async def test_emitter_refuses_a_command_that_does_not_fit_in_a_frame(
    hass: HomeAssistant, mock_device: MockDevice, entry, size, sent
) -> None:
    # An odd number of intervals, ending with the carrier on, is one byte each; two
    # bytes make the one that is longer than 25.5 ms.
    timings = [500 if n % 2 == 0 else -500 for n in range(size - 1 + size % 2)]
    if size % 2 == 0:
        timings[0] = 30_000
    command = RawCommand(38000, tuple(timings))
    assert len(timings_to_wave(command.get_raw_timings())) == size

    if sent:
        await async_send_command(hass, EMITTER, command)
    else:
        with pytest.raises(HomeAssistantError):
            await async_send_command(hass, EMITTER, command)

    assert len(mock_device.waves) == sent


@pytest.mark.parametrize(("status", "message"), [(1, REFUSED), (None, NOT_RESPONDING)])
async def test_emitter_reports_a_send_the_device_refuses_or_does_not_answer(
    hass: HomeAssistant, mock_device: MockDevice, entry, status, message
) -> None:
    mock_device.send_status = status

    with pytest.raises(HomeAssistantError) as error:
        await async_send_command(hass, EMITTER, RawCommand(38000))
    assert str(error.value) == message


async def test_each_window_passes_its_signal_to_the_receiver(
    hass: HomeAssistant, mock_device: MockDevice, entry
) -> None:
    signals: list[InfraredReceivedSignal] = []
    async_subscribe_receiver(hass, RECEIVER, lambda s: signals.append(s) or True)
    attributes = hass.states.get(RECEIVER).attributes
    assert (attributes["capture_switch"], attributes["capture_mode"]) == (SWITCH, "single")

    for n in range(1, 4):
        await turn(hass, "turn_on")
        await mock_device.learning.wait()
        assert hass.states.get(SWITCH).state == STATE_ON
        assert capturing(hass)
        ends_at = dt_util.parse_datetime(hass.states.get(RECEIVER).attributes["window_ends_at"])
        assert timedelta(seconds=29) < ends_at - dt_util.utcnow() <= timedelta(seconds=30)

        mock_device.answer_learn(WAVE)
        await settle(hass)

        assert [(s.timings, s.modulation) for s in signals] == [(wave_to_timings(WAVE), None)] * n
        assert hass.states.get(SWITCH).state == STATE_OFF
        assert not capturing(hass)
        assert hass.states.get(RECEIVER).attributes["window_ends_at"] is None


async def test_window_without_a_signal_closes_quietly(
    hass: HomeAssistant, mock_device: MockDevice, entry, caplog
) -> None:
    signals: list[InfraredReceivedSignal] = []
    async_subscribe_receiver(hass, RECEIVER, lambda s: signals.append(s) or True)
    await turn(hass, "turn_on")
    await mock_device.learning.wait()

    with caplog.at_level(logging.WARNING):
        mock_device.answer_learn(None)
        await settle(hass)

    assert signals == []
    assert hass.states.get(SWITCH).state == STATE_OFF
    assert not own_logs(caplog)


async def test_turning_off_closes_the_window_at_once_and_quietly(
    hass: HomeAssistant, mock_device: MockDevice, entry, caplog
) -> None:
    with caplog.at_level(logging.WARNING):
        await turn(hass, "turn_off")  # while not listening
        await turn(hass, "turn_on")
        await mock_device.learning.wait()
        await turn(hass, "turn_off")
        await asyncio.wait_for(mock_device.learn_closed.wait(), 1)
        await settle(hass)

    assert mock_device.learn_requests == 1
    assert hass.states.get(SWITCH).state == STATE_OFF
    assert not capturing(hass)
    assert not own_logs(caplog)


async def test_turning_off_before_the_device_listens_is_not_a_failure(
    hass: HomeAssistant, mock_device: MockDevice, entry
) -> None:
    # The learn command waits for the sensor polling to finish.
    mock_device.answer_sensor.clear()
    polling = asyncio.create_task(entry.runtime_data.coordinator.async_refresh())
    await asyncio.sleep(0.05)
    turning_on = asyncio.create_task(turn(hass, "turn_on"))
    await asyncio.sleep(0.05)
    assert not turning_on.done()

    await turn(hass, "turn_off")
    await turning_on

    mock_device.answer_sensor.set()
    await polling
    assert mock_device.learn_requests == 0
    assert hass.states.get(SWITCH).state == STATE_OFF


async def test_turning_on_while_listening_sends_no_second_command(
    hass: HomeAssistant, mock_device: MockDevice, entry
) -> None:
    await turn(hass, "turn_on")
    await mock_device.learning.wait()

    await turn(hass, "turn_on")

    assert mock_device.learn_requests == 1
    mock_device.answer_learn(None)
    await settle(hass)


async def test_turning_on_a_device_that_does_not_answer_fails(
    hass: HomeAssistant, mock_device: MockDevice, entry
) -> None:
    await mock_device.stop()

    with pytest.raises(HomeAssistantError) as error:
        await turn(hass, "turn_on")
    await settle(hass)

    assert str(error.value) == NOT_RESPONDING
    assert hass.states.get(SWITCH).state == STATE_OFF
    assert not capturing(hass)


async def test_failure_after_the_window_opened_is_logged(
    hass: HomeAssistant, mock_device: MockDevice, entry, caplog
) -> None:
    await turn(hass, "turn_on")
    await mock_device.learning.wait()

    with caplog.at_level(logging.ERROR):
        mock_device.drop_learn()
        await settle(hass)

    assert [r.levelno for r in own_logs(caplog)] == [logging.ERROR]
    assert hass.states.get(SWITCH).state == STATE_OFF


async def test_unloading_while_listening_closes_the_window_at_once(
    hass: HomeAssistant, mock_device: MockDevice, entry
) -> None:
    await turn(hass, "turn_on")
    await mock_device.learning.wait()

    await hass.config_entries.async_unload(entry.entry_id)

    await asyncio.wait_for(mock_device.learn_closed.wait(), 1)


async def test_capture_switch_names_the_switch_while_there_is_one(
    hass: HomeAssistant, mock_device: MockDevice, entry
) -> None:
    ent_reg = er.async_get(hass)

    ent_reg.async_update_entity(SWITCH, new_entity_id="switch.ir_listen")
    await hass.async_block_till_done()
    assert hass.states.get(RECEIVER).attributes["capture_switch"] == "switch.ir_listen"

    ent_reg.async_remove("switch.ir_listen")
    await hass.async_block_till_done()
    assert hass.states.get(RECEIVER).attributes["capture_switch"] is None
