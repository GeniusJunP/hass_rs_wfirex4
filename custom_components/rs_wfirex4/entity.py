"""Base entity of the RS-WFIREX4 device itself."""

from homeassistant.helpers.entity import Entity

from . import Wfirex4Data


class Wfirex4Entity(Entity):
    """An entity of the RS-WFIREX4, named "<device name> <label>"."""

    _attr_should_poll = False

    def __init__(self, data: Wfirex4Data, key: str, label: str) -> None:
        """Initialize the entity."""
        # The name is set in full rather than with has_entity_name, which would
        # derive the shown name from the device and change it when the device is
        # renamed.
        self._attr_name = f"{data.name} {label}"
        self._attr_unique_id = f"wfirex4_{data.mac}_{key}"
        self._attr_device_info = data.device_info
