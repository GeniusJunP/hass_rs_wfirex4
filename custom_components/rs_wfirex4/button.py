"""A button for each learned command, under a device for each remote."""

from homeassistant.components.button import DOMAIN as BUTTON_DOMAIN, ButtonEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import Wfirex4ConfigEntry, Wfirex4Data
from .const import DOMAIN
from .protocol import Wfirex4Error


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Wfirex4ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the buttons of the learned commands, and follow learning and deletion."""
    data = entry.runtime_data
    commands = data.commands

    async_add_entities(
        LearnedButton(data, device, command)
        for device, device_commands in commands.codes.items()
        for command in device_commands
    )

    @callback
    def on_change(device: str, command: str, added: bool) -> None:
        if added:
            async_add_entities([LearnedButton(data, device, command)])
            return
        ent_reg = er.async_get(hass)
        if entity_id := ent_reg.async_get_entity_id(
            BUTTON_DOMAIN, DOMAIN, button_unique_id(data.mac, device, command)
        ):
            ent_reg.async_remove(entity_id)
        if device not in commands.codes:
            dev_reg = dr.async_get(hass)
            if remote := dev_reg.async_get_device_by_identifier(
                remote_identifier(data.mac, device), entry.entry_id
            ):
                dev_reg.async_remove_device(remote.id)

    entry.async_on_unload(commands.async_add_listener(on_change))


def remote_identifier(mac: str, device: str) -> tuple[str, str]:
    """Return the device registry identifier of a learned remote."""
    return (DOMAIN, f"{mac}_{device}")


def button_unique_id(mac: str, device: str, command: str) -> str:
    """Return the unique id of the button of a learned command."""
    return f"wfirex4_{mac}_{device}_{command}"


class LearnedButton(ButtonEntity):
    """Sends one learned command."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, data: Wfirex4Data, device: str, command: str) -> None:
        """Initialize the button."""
        self._commands = data.commands
        self._device = device
        self._command = command
        self._attr_name = command
        self._attr_unique_id = button_unique_id(data.mac, device, command)
        self._attr_device_info = DeviceInfo(
            identifiers={remote_identifier(data.mac, device)},
            name=device,
            via_device_id=data.device_id,
        )

    async def async_press(self) -> None:
        """Send the command."""
        try:
            await self._commands.async_send(self._device, self._command)
        except Wfirex4Error as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="send_failed",
                translation_placeholders={"command": self._command, "error": str(err)},
            ) from err
