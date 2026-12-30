"""Switch that makes the RS-WFIREX4 listen for one IR signal."""

import asyncio
import logging
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import Wfirex4ConfigEntry, Wfirex4Data
from .entity import Wfirex4Entity
from .helpers import error_message
from .protocol import Wfirex4Error, Wfirex4NothingLearnedError
from .receiver import Wfirex4StoppedError

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Wfirex4ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the listen switch."""
    async_add_entities([Wfirex4ListenSwitch(entry.runtime_data)])


class Wfirex4ListenSwitch(Wfirex4Entity, SwitchEntity):
    """On while the device listens; turns off after one signal or the window.

    What the device hears goes to the infrared receiver entity; the switch stores
    nothing.
    """

    def __init__(self, data: Wfirex4Data) -> None:
        """Initialize the switch."""
        super().__init__(data, "listen", "Listen")
        self._receiver = data.receiver
        self._host = data.client.host

    @property
    def is_on(self) -> bool:
        """Return whether the device is listening."""
        return self._receiver.listening

    async def async_added_to_hass(self) -> None:
        """Tell the receiver this entity id, and follow the receiver."""
        await super().async_added_to_hass()
        # Added again under the new entity id when the entity id changes.
        self._receiver.async_set_capture_switch(self.entity_id)
        self.async_on_remove(lambda: self._receiver.async_set_capture_switch(None))
        self.async_on_remove(
            self._receiver.async_add_listener(lambda _: self.async_write_ha_state())
        )

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Make the device listen.

        Returns once the device has the learn command, or once listening was
        turned off before that.
        """
        if self._receiver.listening:
            return
        try:
            task = await self._receiver.async_listen()
        except Wfirex4StoppedError:
            return
        except Wfirex4Error as err:
            raise HomeAssistantError(**error_message(err, self._host)) from err
        task.add_done_callback(self._on_window_closed)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Stop listening."""
        self._receiver.async_stop()

    def _on_window_closed(self, task: asyncio.Task[bytes]) -> None:
        # Nothing awaits the task once the window is open, so its error is
        # reported here: the switch turning off is all a caller sees of it.
        if task.cancelled():
            return
        err = task.exception()
        if isinstance(err, (Wfirex4NothingLearnedError, Wfirex4StoppedError)):
            _LOGGER.debug("%s heard nothing: %s", self.entity_id, err)
        elif err is not None:
            _LOGGER.error("%s stopped listening: %s", self.entity_id, err)
