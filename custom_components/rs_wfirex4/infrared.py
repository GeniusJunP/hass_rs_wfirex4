"""Infrared emitter and receiver of the device, for the infrared entity platform."""

from typing import Any

from homeassistant.components.infrared import (
    InfraredCommand,
    InfraredEmitterEntity,
    InfraredReceivedSignal,
    InfraredReceiverEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import Wfirex4ConfigEntry, Wfirex4Data
from .const import DOMAIN
from .coordinator import Wfirex4Coordinator
from .entity import Wfirex4Entity
from .protocol import Wfirex4Error, timings_to_wave, wave_to_timings

# The device sends on a fixed 38 kHz carrier (https://gcd.org/blog/2020/09/1357/).
# A receiver for 38 kHz passes about f0/10 around it at -3 dB (Vishay TSOP382xx),
# so commands for 36-40 kHz are sent on it, and those for other carriers, which
# such a receiver would not hear, are refused.
CARRIER_RANGE = range(36_000, 40_001)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Wfirex4ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the infrared emitter and receiver."""
    async_add_entities(
        [
            Wfirex4InfraredEmitter(entry.runtime_data),
            Wfirex4InfraredReceiver(entry.runtime_data),
        ]
    )


class Wfirex4InfraredEmitter(Wfirex4Entity, InfraredEmitterEntity):
    """Infrared emitter of the device."""

    def __init__(self, data: Wfirex4Data) -> None:
        """Initialize the emitter."""
        super().__init__(data, "infrared", "Infrared")
        self._client = data.client

    async def async_send_command(self, command: InfraredCommand) -> None:
        """Send an IR command.

        command.repeat_count is not applied here: the protocols that repeat already
        include the repeats in get_raw_timings().
        """
        if command.modulation not in CARRIER_RANGE:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="unsupported_carrier",
                translation_placeholders={"modulation": str(command.modulation)},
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


class Wfirex4InfraredReceiver(
    Wfirex4Entity, CoordinatorEntity[Wfirex4Coordinator], InfraredReceiverEntity
):
    """Infrared receiver of the device.

    It hears signals only while the device listens, while the listen switch is on.
    The capture attributes tell HAIR and similar integrations so, and which switch
    opens the window. The sensor polling tells whether the device answers.
    """

    def __init__(self, data: Wfirex4Data) -> None:
        """Initialize the receiver."""
        super().__init__(data, "infrared_receiver", "Infrared Receiver")
        CoordinatorEntity.__init__(self, data.coordinator)
        self._receiver = data.receiver

    async def async_added_to_hass(self) -> None:
        """Follow the receiver."""
        await super().async_added_to_hass()
        self.async_on_remove(self._receiver.async_add_listener(self._on_receiver))

    def _on_receiver(self, wave: bytes | None) -> None:
        if wave is None:
            self.async_write_ha_state()
        else:
            # The device does not report the carrier of what it heard.
            self._handle_received_signal(
                InfraredReceivedSignal(timings=wave_to_timings(wave))
            )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the capture window, in the attributes HAIR reads."""
        ends_at = self._receiver.window_ends_at
        return {
            "capturing": self._receiver.listening,
            "capture_switch": self._receiver.capture_switch,
            "window_ends_at": ends_at.isoformat() if ends_at else None,
            "capture_mode": "single",
        }
