"""Config flow and options flow of the RS-WFIREX4 integration."""

import logging
from typing import Any

import probatio
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST, CONF_MAC, CONF_NAME, CONF_SCAN_INTERVAL
from homeassistant.core import callback
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo

from .client import Wfirex4Client
from .const import CONF_HUMI_OFFSET, CONF_TEMP_OFFSET, DEFAULT_OPTIONS, DOMAIN
from .helpers import default_name
from .protocol import Wfirex4Error

_LOGGER = logging.getLogger(__name__)

OPTION_FIELDS = {
    probatio.Optional(
        CONF_SCAN_INTERVAL, default=DEFAULT_OPTIONS[CONF_SCAN_INTERVAL]
    ): probatio.All(probatio.Coerce(int), probatio.Range(min=1)),
    probatio.Optional(
        CONF_TEMP_OFFSET, default=DEFAULT_OPTIONS[CONF_TEMP_OFFSET]
    ): probatio.Coerce(float),
    probatio.Optional(
        CONF_HUMI_OFFSET, default=DEFAULT_OPTIONS[CONF_HUMI_OFFSET]
    ): probatio.Coerce(float),
}
USER_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_HOST): str,
        probatio.Required(CONF_MAC): str,
        probatio.Required(CONF_NAME): str,
        **OPTION_FIELDS,
    }
)
OPTIONS_SCHEMA = probatio.Schema(OPTION_FIELDS)


async def _async_can_connect(host: str) -> bool:
    """Return whether an RS-WFIREX4 answers at the host."""
    try:
        await Wfirex4Client(host).async_fetch_sensor()
    except Wfirex4Error as err:
        _LOGGER.warning("No RS-WFIREX4 answers at %s: %s", host, err)
        return False
    return True


class Wfirex4ConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add an RS-WFIREX4 by its host and MAC, entered or found by DHCP."""

    VERSION = 1
    MINOR_VERSION = 2

    def __init__(self) -> None:
        """Initialize the flow."""
        self._discovered: dict[str, str] = {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the host, the MAC, the name and the options."""
        errors: dict[str, str] = {}
        if user_input is not None:
            mac = format_mac(user_input[CONF_MAC])
            await self.async_set_unique_id(mac.replace(":", ""))
            self._abort_if_unique_id_configured()
            if await _async_can_connect(user_input[CONF_HOST]):
                return self.async_create_entry(
                    title=user_input[CONF_NAME],
                    data={
                        CONF_HOST: user_input[CONF_HOST],
                        CONF_MAC: mac,
                        CONF_NAME: user_input[CONF_NAME],
                    },
                    options={key: user_input[key] for key in DEFAULT_OPTIONS},
                )
            errors["base"] = "cannot_connect"

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                USER_SCHEMA, user_input or self._discovered
            ),
            errors=errors,
        )

    async def async_step_dhcp(
        self, discovery_info: DhcpServiceInfo
    ) -> ConfigFlowResult:
        """Follow a new IP of a configured device, or offer to add a new one."""
        mac = format_mac(discovery_info.macaddress)
        await self.async_set_unique_id(mac.replace(":", ""))
        self._abort_if_unique_id_configured(updates={CONF_HOST: discovery_info.ip})

        if not await _async_can_connect(discovery_info.ip):
            return self.async_abort(reason="cannot_connect")

        name = default_name(mac)
        self._discovered = {CONF_HOST: discovery_info.ip, CONF_MAC: mac, CONF_NAME: name}
        self.context["title_placeholders"] = {"name": name}
        return await self.async_step_user()

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> Wfirex4OptionsFlow:
        """Return the options flow."""
        return Wfirex4OptionsFlow()


class Wfirex4OptionsFlow(OptionsFlowWithReload):
    """Edit the scan interval and the sensor offsets."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the options."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                OPTIONS_SCHEMA, self.config_entry.options
            ),
        )
