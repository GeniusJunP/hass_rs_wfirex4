"""Infrared emitter of the RS-WFIREX4, for the infrared entity platform."""

import logging

from homeassistant.components.infrared import InfraredCommand, InfraredEmitterEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import Wfirex4ConfigEntry, Wfirex4Data
from .const import DOMAIN
from .entity import Wfirex4Entity
from .protocol import Wfirex4Error, timings_to_wave

_LOGGER = logging.getLogger(__name__)

# The carrier of the device is fixed. Receivers usually accept the 36-40 kHz carriers
# other protocols use, so a command is sent whatever modulation it asks for.
CARRIER_FREQUENCY = 38000


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Wfirex4ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the infrared emitter."""
    async_add_entities([Wfirex4InfraredEmitter(entry.runtime_data)])


class Wfirex4InfraredEmitter(Wfirex4Entity, InfraredEmitterEntity):
    """Infrared emitter of the RS-WFIREX4."""

    def __init__(self, data: Wfirex4Data) -> None:
        """Initialize the emitter."""
        super().__init__(data, "infrared", "Infrared")
        self._client = data.client

    async def async_send_command(self, command: InfraredCommand) -> None:
        """Send an IR command.

        command.repeat_count is not applied here: the protocols that repeat already
        include the repeats in get_raw_timings().
        """
        if command.modulation != CARRIER_FREQUENCY:
            _LOGGER.debug(
                "Sending %s Hz command with the fixed %s Hz carrier",
                command.modulation,
                CARRIER_FREQUENCY,
            )
        try:
            await self._client.async_send_wave(
                timings_to_wave(command.get_raw_timings())
            )
        except Wfirex4Error as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="emit_failed",
                translation_placeholders={"error": str(err)},
            ) from err
