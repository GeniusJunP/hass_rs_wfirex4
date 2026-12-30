"""The RS-WFIREX4 integration."""

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_MAC, CONF_NAME, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.device_registry import DeviceInfo, format_mac

from .client import Wfirex4Client
from .const import CONF_MODEL, DEFAULT_OPTIONS, DOMAIN, Model
from .coordinator import Wfirex4Coordinator
from .helpers import (
    ALL_SENSORS,
    build_device_info,
    default_name,
    model_sensors,
    unique_id,
)
from .receiver import Wfirex4Receiver

PLATFORMS = [Platform.SENSOR, Platform.INFRARED, Platform.SWITCH]

# The keys of the entities other than the sensors.
OTHER_KEYS = ("infrared", "infrared_receiver", "listen")


@dataclass(frozen=True, slots=True)
class Wfirex4Data:
    """The objects of one loaded config entry, made anew at each setup."""

    mac: str
    name: str
    device_info: DeviceInfo
    client: Wfirex4Client
    coordinator: Wfirex4Coordinator
    receiver: Wfirex4Receiver
    # The keys of the sensors to set up.
    sensors: tuple[str, ...]


type Wfirex4ConfigEntry = ConfigEntry[Wfirex4Data]


async def async_setup_entry(hass: HomeAssistant, entry: Wfirex4ConfigEntry) -> bool:
    """Set up a config entry."""
    mac = entry.data[CONF_MAC]
    name = entry.data[CONF_NAME]
    model = Model(entry.data[CONF_MODEL]) if CONF_MODEL in entry.data else None

    if model is None:
        ir.async_create_issue(
            hass,
            DOMAIN,
            _model_issue_id(entry),
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="model_unknown",
            translation_placeholders={"name": name},
        )
    else:
        ir.async_delete_issue(hass, DOMAIN, _model_issue_id(entry))

    device_info = build_device_info(mac, name, model)
    device = dr.async_get(hass).async_get_or_create_from_info(
        config_entry_id=entry.entry_id, device_info=device_info
    )
    # Until the model is chosen, the sensors it may have are kept.
    _async_remove_others(
        hass, entry, device.id, model_sensors(model) if model else ALL_SENSORS
    )

    # After the registries, which do not need the device: it may be offline.
    client = Wfirex4Client(entry.data[CONF_HOST])
    coordinator = Wfirex4Coordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()

    receiver = Wfirex4Receiver(
        client,
        lambda coro: entry.async_create_background_task(
            hass, coro, f"{DOMAIN} {mac} listen", eager_start=False
        ),
    )
    entry.runtime_data = Wfirex4Data(
        mac=mac,
        name=name,
        device_info=device_info,
        client=client,
        coordinator=coordinator,
        receiver=receiver,
        sensors=model_sensors(model),
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


@callback
def _async_remove_others(
    hass: HomeAssistant, entry: ConfigEntry, device_id: str, sensors: tuple[str, ...]
) -> None:
    """Remove the entities and devices of the entry other than these.

    They are the sensors a model does not have, and the remote, the buttons and
    the devices of the learned remotes of earlier versions.
    """
    keep = {unique_id(entry.data[CONF_MAC], key) for key in (*sensors, *OTHER_KEYS)}
    ent_reg = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        if entity.unique_id not in keep:
            ent_reg.async_remove(entity.entity_id)
    dev_reg = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(dev_reg, entry.entry_id):
        if device.id != device_id:
            dev_reg.async_remove_device(device.id)


def _model_issue_id(entry: ConfigEntry) -> str:
    return f"model_unknown_{entry.entry_id}"


async def async_unload_entry(hass: HomeAssistant, entry: Wfirex4ConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove the repair issue of a removed config entry."""
    ir.async_delete_issue(hass, DOMAIN, _model_issue_id(entry))


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Migrate a config entry from an earlier version.

    Home Assistant refuses an entry of a later version before it calls this.
    """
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

    if entry.minor_version < 3:
        # Earlier versions formatted the MAC and filled in a missing name, which
        # entries imported from configuration.yaml could lack, at each setup.
        mac = format_mac(entry.data[CONF_MAC])
        hass.config_entries.async_update_entry(
            entry,
            data={
                **entry.data,
                CONF_MAC: mac,
                CONF_NAME: entry.data.get(CONF_NAME) or default_name(mac, "RS-WFIREX4"),
            },
            minor_version=3,
        )
    return True
