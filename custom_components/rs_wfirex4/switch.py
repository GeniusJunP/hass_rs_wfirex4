"""Switch that makes the RS-WFIREX4 listen for one IR signal."""

import logging
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import Wfirex4ConfigEntry, Wfirex4Data
from .entity import Wfirex4Entity
from .protocol import Wfirex4Error, Wfirex4NothingLearnedError
from .receiver import Wfirex4StoppedError

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Wfirex4ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the listen switch."""
    async_add_entities([Wfirex4ListenSwitch(entry)])


class Wfirex4ListenSwitch(Wfirex4Entity, SwitchEntity):
    """On while the device listens; turns off after one signal or the window.

    What it hears goes to the infrared receiver only; learned commands are stored
    by remote.learn_command.
    """

    def __init__(self, entry: Wfirex4ConfigEntry) -> None:
        """Initialize the switch."""
        data: Wfirex4Data = entry.runtime_data
        super().__init__(data, "listen", "Listen")
        self._entry = entry
        self._receiver = data.receiver

    @property
    def is_on(self) -> bool:
        """Return whether the device is listening."""
        return self._receiver.listening

    async def async_added_to_hass(self) -> None:
        """Tell the receiver this entity id, and follow the receiver."""
        # Added again under the new entity id when the entity id changes.
        self._receiver.async_set_capture_switch(self.entity_id)
        self.async_on_remove(lambda: self._receiver.async_set_capture_switch(None))
        self.async_on_remove(
            self._receiver.async_add_listener(lambda _: self.async_write_ha_state())
        )

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Start listening, unless the device already listens."""
        if not self._receiver.listening:
            self._entry.async_create_background_task(
                self.hass, self._async_listen(), f"{self.entity_id} listen"
            )

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Stop listening."""
        self._receiver.async_stop()

    async def _async_listen(self) -> None:
        try:
            await self._receiver.async_receive()
        except (Wfirex4NothingLearnedError, Wfirex4StoppedError) as err:
            _LOGGER.debug("%s heard nothing: %s", self.entity_id, err)
        except Wfirex4Error as err:
            _LOGGER.warning("%s could not listen: %s", self.entity_id, err)
