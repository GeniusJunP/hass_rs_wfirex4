"""Base entity of the device itself."""

from homeassistant.helpers.entity import Entity

from . import Wfirex4Data
from .helpers import unique_id


class Wfirex4Entity(Entity):
    """An entity of the device, named "<device name> <label>"."""

    _attr_should_poll = False

    def __init__(self, data: Wfirex4Data, key: str, label: str) -> None:
        """Initialize the entity."""
        # The name is set in full rather than with has_entity_name, which would
        # derive the shown name from the device and change it when the device is
        # renamed.
        self._attr_name = f"{data.name} {label}"
        self._attr_unique_id = unique_id(data.mac, key)
        self._attr_device_info = data.device_info
