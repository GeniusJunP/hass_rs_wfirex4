"""The RS-WFIREX4 integration."""

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_MAC, CONF_NAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceInfo, format_mac

from .client import Wfirex4Client
from .commands import LearnedCommands
from .const import DEFAULT_OPTIONS
from .coordinator import Wfirex4Coordinator
from .helpers import build_device_info, default_name
from .receiver import Wfirex4Receiver

PLATFORMS = [
    Platform.SENSOR,
    Platform.REMOTE,
    Platform.BUTTON,
    Platform.INFRARED,
    Platform.SWITCH,
]


@dataclass(frozen=True, slots=True)
class Wfirex4Data:
    """The objects of one loaded config entry, made anew at each setup."""

    mac: str
    name: str
    device_info: DeviceInfo
    # The device registry id of the RS-WFIREX4, which the learned remotes are via.
    device_id: str
    client: Wfirex4Client
    coordinator: Wfirex4Coordinator
    commands: LearnedCommands
    receiver: Wfirex4Receiver


type Wfirex4ConfigEntry = ConfigEntry[Wfirex4Data]


async def async_setup_entry(hass: HomeAssistant, entry: Wfirex4ConfigEntry) -> bool:
    """Set up a config entry."""
    mac = format_mac(entry.data[CONF_MAC])
    name = entry.data.get(CONF_NAME) or default_name(mac)

    client = Wfirex4Client(entry.data[CONF_HOST])
    coordinator = Wfirex4Coordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()

    commands = LearnedCommands(hass, client, mac)
    await commands.async_load()

    device_info = build_device_info(mac, name)
    device = dr.async_get(hass).async_get_or_create_from_info(
        config_entry_id=entry.entry_id, device_info=device_info
    )

    entry.runtime_data = Wfirex4Data(
        mac=mac,
        name=name,
        device_info=device_info,
        device_id=device.id,
        client=client,
        coordinator=coordinator,
        commands=commands,
        receiver=Wfirex4Receiver(client),
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: Wfirex4ConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Migrate a config entry from an earlier version."""
    if entry.version > 1:
        return False

    if entry.minor_version < 2:
        # The user step stored the options in the data, and the options flow only
        # wrote them to the options when they were edited.
        data = dict(entry.data)
        options = {key: data.pop(key, value) for key, value in DEFAULT_OPTIONS.items()}
        hass.config_entries.async_update_entry(
            entry,
            data=data,
            options={**options, **entry.options},
            minor_version=2,
        )
    return True
