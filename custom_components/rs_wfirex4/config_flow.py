"""Config flow and options flow of the RS-WFIREX4 integration."""

import logging
import re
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
from homeassistant.helpers.selector import SelectSelector, SelectSelectorConfig
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo

from .client import Wfirex4Client
from .const import (
    CONF_HUMI_OFFSET,
    CONF_MODEL,
    CONF_TEMP_OFFSET,
    DEFAULT_OPTIONS,
    DHCP_HOSTNAMES,
    DOMAIN,
    Model,
)
from .helpers import default_name, model_sensors
from .protocol import Wfirex4Error

_LOGGER = logging.getLogger(__name__)

# A MAC as format_mac returns it; it returns what it does not recognize unchanged.
MAC_PATTERN = re.compile(r"[0-9a-f]{2}(:[0-9a-f]{2}){5}")

MODEL_FIELD = {
    probatio.Required(CONF_MODEL): SelectSelector(
        SelectSelectorConfig(options=list(Model))
    )
}
USER_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_HOST): str,
        probatio.Required(CONF_MAC): str,
        probatio.Required(CONF_NAME): str,
        **MODEL_FIELD,
    }
)
MODEL_SCHEMA = probatio.Schema(MODEL_FIELD)


def _options_schema(model: Model | None) -> probatio.Schema:
    """Return the options of the sensors of the model."""
    fields = {
        probatio.Optional(
            CONF_SCAN_INTERVAL, default=DEFAULT_OPTIONS[CONF_SCAN_INTERVAL]
        ): probatio.All(probatio.Coerce(int), probatio.Range(min=1)),
        probatio.Optional(
            CONF_TEMP_OFFSET, default=DEFAULT_OPTIONS[CONF_TEMP_OFFSET]
        ): probatio.Coerce(float),
    }
    if "humidity" in model_sensors(model):
        fields[
            probatio.Optional(
                CONF_HUMI_OFFSET, default=DEFAULT_OPTIONS[CONF_HUMI_OFFSET]
            )
        ] = probatio.Coerce(float)
    return probatio.Schema(fields)


async def _async_can_connect(host: str) -> bool:
    """Return whether the device answers at the host."""
    try:
        await Wfirex4Client(host).async_fetch_sensor()
    except Wfirex4Error as err:
        _LOGGER.warning("No device answers at %s: %s", host, err)
        return False
    return True


class Wfirex4ConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a device by its host, MAC and model, entered or found by DHCP."""

    VERSION = 1
    MINOR_VERSION = 3

    def __init__(self) -> None:
        """Initialize the flow."""
        self._discovered: dict[str, str] = {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the host, the MAC, the name and the model.

        The options start at their defaults, and the options flow changes them.
        """
        errors: dict[str, str] = {}
        if user_input is not None:
            mac = format_mac(user_input[CONF_MAC])
            if not MAC_PATTERN.fullmatch(mac):
                errors[CONF_MAC] = "invalid_mac"
            else:
                await self.async_set_unique_id(mac.replace(":", ""))
                self._abort_if_unique_id_configured()
                if await _async_can_connect(user_input[CONF_HOST]):
                    return self.async_create_entry(
                        title=user_input[CONF_NAME],
                        data={
                            CONF_HOST: user_input[CONF_HOST],
                            CONF_MAC: mac,
                            CONF_NAME: user_input[CONF_NAME],
                            CONF_MODEL: user_input[CONF_MODEL],
                        },
                        options=dict(DEFAULT_OPTIONS),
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
        """Follow the new IP of a configured device, or offer the device.

        A host name of a known model fills in the model of a configured device that
        has none; one that has a model keeps it.
        """
        mac = format_mac(discovery_info.macaddress)
        model = DHCP_HOSTNAMES.get(discovery_info.hostname)
        unique_id = mac.replace(":", "")
        updates: dict[str, str] = {CONF_HOST: discovery_info.ip}
        entry = self.hass.config_entries.async_entry_for_domain_unique_id(
            DOMAIN, unique_id
        )
        if model and entry and CONF_MODEL not in entry.data:
            updates[CONF_MODEL] = model
        await self.async_set_unique_id(unique_id)
        self._abort_if_unique_id_configured(updates=updates)

        if not await _async_can_connect(discovery_info.ip):
            return self.async_abort(reason="cannot_connect")

        name = default_name(mac, model or "RS-WFIREX")
        self._discovered = {CONF_HOST: discovery_info.ip, CONF_MAC: mac, CONF_NAME: name}
        if model:
            self._discovered[CONF_MODEL] = model
        self.context["title_placeholders"] = {"name": name}
        return await self.async_step_user()

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the model again."""
        entry = self._get_reconfigure_entry()
        if user_input is not None:
            return self.async_update_reload_and_abort(
                entry, data_updates={CONF_MODEL: user_input[CONF_MODEL]}
            )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(MODEL_SCHEMA, entry.data),
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> Wfirex4OptionsFlow:
        """Return the options flow."""
        return Wfirex4OptionsFlow()


class Wfirex4OptionsFlow(OptionsFlowWithReload):
    """Edit the scan interval and the offsets of the sensors of the model."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the options."""
        if user_input is not None:
            # The options a model does not show keep their values.
            return self.async_create_entry(
                data={**self.config_entry.options, **user_input}
            )
        model = self.config_entry.data.get(CONF_MODEL)
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                _options_schema(Model(model) if model else None),
                self.config_entry.options,
            ),
        )
