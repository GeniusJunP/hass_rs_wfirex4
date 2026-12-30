"""Tests for adding a device, following it by DHCP, and its model and options."""

from datetime import timedelta

import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_HOST, CONF_MAC, CONF_NAME, CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType, InvalidData
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from pytest_socket import socket_allow_hosts

from custom_components.rs_wfirex4.const import (
    CONF_HUMI_OFFSET,
    CONF_MODEL,
    CONF_TEMP_OFFSET,
    DEFAULT_OPTIONS,
    DOMAIN,
)

from .common import HOST, MAC, MockDevice, discover, mock_entry, setup_entry

USER_INPUT = {
    CONF_HOST: HOST,
    CONF_MAC: MAC.upper(),
    CONF_NAME: "Test",
    CONF_MODEL: "RS-WFIREXU",
}


def form_values(result) -> dict:
    """Return the fields of a form, with the values it suggests."""
    return {
        str(marker): (marker.description or {}).get("suggested_value")
        for marker in result["data_schema"].schema
    }


async def add_device(hass: HomeAssistant, mac: str = USER_INPUT[CONF_MAC]):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {**USER_INPUT, CONF_MAC: mac}
    )


@pytest.mark.parametrize("mac", [MAC.upper(), "00-1C-C2-00-00-01", "001cc2000001"])
async def test_adding_a_device_stores_its_model_with_default_options(
    hass: HomeAssistant, mock_device: MockDevice, mac
) -> None:
    result = await add_device(hass, mac)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {**USER_INPUT, CONF_MAC: MAC}
    assert result["options"] == DEFAULT_OPTIONS


@pytest.mark.parametrize("mac", ["", "RS-WFIREXU", "00:1c:c2:00:00", "00:1c:c2:00:00:0g"])
async def test_adding_a_device_asks_again_for_a_text_that_is_not_a_mac(
    hass: HomeAssistant, mock_device: MockDevice, mac
) -> None:
    result = await add_device(hass, mac)

    assert result["errors"] == {CONF_MAC: "invalid_mac"}


async def test_adding_a_device_that_does_not_answer_shows_an_error(
    hass: HomeAssistant, socket_enabled: None
) -> None:
    result = await add_device(hass)

    assert result["errors"] == {"base": "cannot_connect"}


async def test_adding_a_configured_device_again_aborts(hass: HomeAssistant) -> None:
    mock_entry().add_to_hass(hass)

    result = await add_device(hass)

    assert result["reason"] == "already_configured"


@pytest.mark.parametrize(
    ("hostname", "model", "name"),
    [("wfirexu", "RS-WFIREXU", "RS-WFIREXU (000001)"), ("esp-1", None, "RS-WFIREX (000001)")],
)
async def test_dhcp_offers_a_device_with_the_model_of_its_host_name(
    hass: HomeAssistant, mock_device: MockDevice, hostname, model, name
) -> None:
    result = await discover(hass, hostname)

    assert result["type"] is FlowResultType.FORM
    values = form_values(result)
    assert (values[CONF_MODEL], values[CONF_NAME], values[CONF_HOST]) == (model, name, HOST)


async def test_dhcp_does_not_offer_a_device_that_does_not_answer(
    hass: HomeAssistant, socket_enabled: None
) -> None:
    assert (await discover(hass))["reason"] == "cannot_connect"


async def test_dhcp_moves_a_device_to_its_new_address(
    hass: HomeAssistant, mock_device: MockDevice
) -> None:
    # "localhost" and HOST are two addresses of the one simulated device. Where
    # "localhost" is ::1 first, connecting to it is refused and HOST is next.
    socket_allow_hosts([HOST, "::1"])
    entry = await setup_entry(hass, mock_entry(host="localhost"))

    await discover(hass)
    await hass.async_block_till_done()

    assert entry.data[CONF_HOST] == HOST
    assert entry.runtime_data.client.host == HOST


@pytest.mark.parametrize(("model", "after"), [(None, "RS-WFIREXU"), ("RS-WFIREX4", "RS-WFIREX4")])
async def test_dhcp_fills_in_a_missing_model_and_keeps_a_chosen_one(
    hass: HomeAssistant, model, after
) -> None:
    entry = mock_entry(model=model, host="192.0.2.1")
    entry.add_to_hass(hass)

    await discover(hass)

    assert entry.data.get(CONF_MODEL) == after


async def test_reconfigure_sets_the_model_and_its_sensors(
    hass: HomeAssistant, mock_device: MockDevice
) -> None:
    entry = await setup_entry(hass, mock_entry(model=None))
    issue = (DOMAIN, f"model_unknown_{entry.entry_id}")
    assert ir.async_get(hass).async_get_issue(*issue)

    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_MODEL: "RS-WFIREX4"}
    )
    await hass.async_block_till_done()

    assert result["reason"] == "reconfigure_successful"
    assert hass.states.get("sensor.test_humidity") is not None
    assert not ir.async_get(hass).async_get_issue(*issue)

    # A model without the sensor removes it.
    result = await entry.start_reconfigure_flow(hass)
    await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_MODEL: "RS-WFIREXU"}
    )
    await hass.async_block_till_done()

    ent_reg = er.async_get(hass)
    for key in ("humidity", "light"):
        assert not ent_reg.async_get_entity_id("sensor", DOMAIN, f"wfirex4_{MAC}_{key}")


async def test_removing_an_entry_removes_its_model_issue(
    hass: HomeAssistant, mock_device: MockDevice
) -> None:
    entry = await setup_entry(hass, mock_entry(model=None))

    await hass.config_entries.async_remove(entry.entry_id)

    assert not ir.async_get(hass).async_get_issue(DOMAIN, f"model_unknown_{entry.entry_id}")


@pytest.mark.parametrize(
    ("model", "fields"),
    [
        ("RS-WFIREX4", {CONF_SCAN_INTERVAL, CONF_TEMP_OFFSET, CONF_HUMI_OFFSET}),
        ("RS-WFIREXU", {CONF_SCAN_INTERVAL, CONF_TEMP_OFFSET}),
    ],
)
async def test_options_follow_the_sensors_and_apply_at_once(
    hass: HomeAssistant, mock_device: MockDevice, model, fields
) -> None:
    entry = await setup_entry(hass, mock_entry(model=model))

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert set(form_values(result)) == fields
    await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_SCAN_INTERVAL: 17}
    )
    await hass.async_block_till_done()

    assert entry.runtime_data.coordinator.update_interval == timedelta(seconds=17)


async def test_options_keep_an_offset_the_model_does_not_show(
    hass: HomeAssistant, mock_device: MockDevice
) -> None:
    entry = await setup_entry(
        hass, mock_entry(model="RS-WFIREXU", options={CONF_HUMI_OFFSET: 2.0})
    )

    result = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_TEMP_OFFSET: -1.5}
    )

    assert entry.options[CONF_HUMI_OFFSET] == 2.0


async def test_options_refuse_a_scan_interval_below_one_second(
    hass: HomeAssistant, mock_device: MockDevice
) -> None:
    entry = await setup_entry(hass, mock_entry())

    result = await hass.config_entries.options.async_init(entry.entry_id)
    with pytest.raises(InvalidData):
        await hass.config_entries.options.async_configure(
            result["flow_id"], {CONF_SCAN_INTERVAL: 0}
        )
