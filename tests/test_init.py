"""Tests for the sensors of each model, polling, and updating from earlier versions."""

from datetime import timedelta
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import (
    CONF_MAC,
    CONF_NAME,
    CONF_SCAN_INTERVAL,
    STATE_UNAVAILABLE,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from custom_components.rs_wfirex4.const import (
    CONF_HUMI_OFFSET,
    CONF_TEMP_OFFSET,
    DEFAULT_OPTIONS,
    DOMAIN,
)

from .common import (
    HOST,
    INVALID_RESPONSE,
    MAC,
    NOT_RESPONDING,
    MockDevice,
    mock_entry,
    sensor_payload,
    setup_entry,
)

SENSORS = {
    "sensor.test_temperature",
    "sensor.test_humidity",
    "sensor.test_light",
    "sensor.test_reliability",
}
NO_RETRY_WAIT = patch("custom_components.rs_wfirex4.coordinator.RETRY_DELAY", 0)


def temperature(hass: HomeAssistant) -> str:
    return hass.states.get("sensor.test_temperature").state


@pytest.mark.parametrize(
    ("model", "sensors"),
    [
        ("RS-WFIREX4", SENSORS),
        ("RS-WFIREXU", {"sensor.test_temperature", "sensor.test_reliability"}),
        # Until the model is chosen, the sensors of every model.
        (None, {"sensor.test_temperature", "sensor.test_reliability"}),
    ],
)
async def test_sensors_and_device_follow_the_model(
    hass: HomeAssistant, mock_device: MockDevice, model, sensors
) -> None:
    entry = await setup_entry(hass, mock_entry(model=model))

    assert {s for s in SENSORS if hass.states.get(s)} == sensors
    device = dr.async_get(hass).async_get_device_by_identifier((DOMAIN, MAC), entry.entry_id)
    assert device.model == model
    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"model_unknown_{entry.entry_id}")
    assert (issue is not None) == (model is None)


async def test_sensors_show_the_readings_with_the_offsets(
    hass: HomeAssistant, mock_device: MockDevice
) -> None:
    mock_device.sensor = sensor_payload(temperature=20.0, humidity=50.0, light=120)
    await setup_entry(
        hass, mock_entry(options={CONF_TEMP_OFFSET: 1.5, CONF_HUMI_OFFSET: -3.0})
    )

    assert temperature(hass) == "21.5"
    assert hass.states.get("sensor.test_humidity").state == "47"
    assert hass.states.get("sensor.test_light").state == "120"
    assert hass.states.get("sensor.test_reliability").state == "100"


@pytest.mark.parametrize(("missed", "state"), [(1, "22.4"), (2, "22.4"), (3, STATE_UNAVAILABLE)])
async def test_missed_answers_are_retried_within_an_update(
    hass: HomeAssistant, mock_device: MockDevice, missed, state
) -> None:
    entry = await setup_entry(hass, mock_entry())
    mock_device.missed_sensor_requests = missed

    with NO_RETRY_WAIT:
        await entry.runtime_data.coordinator.async_refresh()

    assert temperature(hass) == state


async def test_every_entity_is_available_only_while_the_device_answers(
    hass: HomeAssistant, mock_device: MockDevice
) -> None:
    entry = await setup_entry(hass, mock_entry())
    entities = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)

    def available() -> set[bool]:
        return {hass.states.get(e.entity_id).state != STATE_UNAVAILABLE for e in entities}

    assert available() == {True}

    await mock_device.stop()
    with NO_RETRY_WAIT:
        await entry.runtime_data.coordinator.async_refresh()
    assert available() == {False}

    await mock_device.start()
    await entry.runtime_data.coordinator.async_refresh()
    assert available() == {True}


async def test_device_that_stops_answering_comes_back(
    hass: HomeAssistant, mock_device: MockDevice
) -> None:
    # The entry tells why it waits, in words that say what to check.
    await mock_device.stop()
    entry = mock_entry()
    entry.add_to_hass(hass)
    with NO_RETRY_WAIT:
        await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert entry.reason == NOT_RESPONDING

    await mock_device.start()
    await hass.config_entries.async_reload(entry.entry_id)
    coordinator = entry.runtime_data.coordinator

    await mock_device.stop()
    with NO_RETRY_WAIT:
        await coordinator.async_refresh()
    assert temperature(hass) == STATE_UNAVAILABLE
    assert str(coordinator.last_exception) == NOT_RESPONDING

    await mock_device.start()
    mock_device.sensor = b"\x18\x00"  # shorter than the readings
    with NO_RETRY_WAIT:
        await coordinator.async_refresh()
    assert str(coordinator.last_exception) == INVALID_RESPONSE

    mock_device.sensor = sensor_payload(temperature=19.0)
    await coordinator.async_refresh()
    assert temperature(hass) == "19.0"


async def test_sensors_are_polled_at_the_scan_interval(
    hass: HomeAssistant, mock_device: MockDevice
) -> None:
    await setup_entry(hass, mock_entry(options={CONF_SCAN_INTERVAL: 17}))
    mock_device.sensor = sensor_payload(temperature=19.0)

    # The coordinator rounds the time down and adds a random fraction of a second.
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=18))
    await hass.async_block_till_done(wait_background_tasks=True)

    assert temperature(hass) == "19.0"


@pytest.mark.parametrize("online", [True, False])
async def test_update_removes_the_learned_commands_and_keeps_other_entries(
    hass: HomeAssistant, mock_device: MockDevice, online
) -> None:
    other_mac = "00:1c:c2:00:00:02"
    if not online:
        await mock_device.stop()
    entry = mock_entry(model=None)
    other = mock_entry(mac=other_mac, name="Other")
    entry.add_to_hass(hass)
    other.add_to_hass(hass)
    ent_reg = er.async_get(hass)
    dev_reg = dr.async_get(hass)
    others = ent_reg.async_get_or_create(
        "sensor", DOMAIN, f"wfirex4_{other_mac}_temperature", config_entry=other
    )
    remote = dev_reg.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, f"{MAC}_TV")}, name="TV"
    )
    for domain, unique_id, device_id in [
        ("remote", f"wfirex4_{MAC}_remote", None),
        ("button", f"wfirex4_{MAC}_TV_Power", remote.id),
        # A sensor the model may have, kept until the model is chosen.
        ("sensor", f"wfirex4_{MAC}_humidity", None),
    ]:
        ent_reg.async_get_or_create(
            domain, DOMAIN, unique_id, config_entry=entry, device_id=device_id
        )

    # Setting up the integration sets up both entries.
    with NO_RETRY_WAIT:
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert (entry.state is ConfigEntryState.LOADED) == online
    assert not {"remote", "button"} & {
        e.domain for e in er.async_entries_for_config_entry(ent_reg, entry.entry_id)
    }
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"model_unknown_{entry.entry_id}")
    assert ent_reg.async_get_entity_id("sensor", DOMAIN, f"wfirex4_{MAC}_humidity")
    assert dev_reg.async_get(remote.id) is None
    assert others.entity_id in ent_reg.entities


@pytest.mark.parametrize(
    ("minor_version", "data", "options"),
    [
        (1, {CONF_SCAN_INTERVAL: 30}, {CONF_TEMP_OFFSET: 1.0}),
        (2, {CONF_NAME: "Living"}, {**DEFAULT_OPTIONS, CONF_TEMP_OFFSET: 1.0}),
    ],
)
async def test_entry_of_an_earlier_version_is_migrated(
    hass: HomeAssistant, mock_device: MockDevice, minor_version, data, options
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=MAC.replace(":", ""),
        data={"host": HOST, CONF_MAC: MAC.upper(), **data},
        options=options,
        version=1,
        minor_version=minor_version,
    )
    await setup_entry(hass, entry)

    assert entry.minor_version == 3
    assert entry.data == {
        "host": HOST,
        CONF_MAC: MAC,
        CONF_NAME: data.get(CONF_NAME, "RS-WFIREX4 (000001)"),
    }
    assert entry.options == {
        **DEFAULT_OPTIONS,
        CONF_SCAN_INTERVAL: data.get(CONF_SCAN_INTERVAL, 60),
        CONF_TEMP_OFFSET: 1.0,
    }
