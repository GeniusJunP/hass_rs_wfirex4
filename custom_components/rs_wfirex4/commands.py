"""The IR commands learned by one RS-WFIREX4: learning, storing, sending, deleting."""

import logging
from collections.abc import Callable, Mapping
from typing import Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.storage import Store

from .client import Wfirex4Client

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
# Codes of all devices used to share this key, before they were stored per device.
LEGACY_CODES_KEY = "rs_wfirex4_codes"

# A hex waveform, or a pair of them for a toggle command learned with `alternative`.
type Code = str | list[str]
# Called with the remote device, the command and whether it was added or deleted.
type Listener = Callable[[str, str, bool], None]


class LearnedCommands:
    """Commands as {remote device: {command: code}}, with a toggle flag per device.

    The flag of a remote device selects the code of its toggle commands that is sent
    next, and flips after each one, so all toggle commands of a device alternate
    together.
    """

    def __init__(self, hass: HomeAssistant, client: Wfirex4Client, mac: str) -> None:
        """Initialize the commands of the device with this MAC."""
        key = f"rs_wfirex4_{mac.replace(':', '')}"
        self._hass = hass
        self._client = client
        self._code_store: Store[dict[str, dict[str, Code]]] = Store(
            hass, STORAGE_VERSION, f"{key}_codes"
        )
        self._flag_store: Store[dict[str, int]] = Store(
            hass, STORAGE_VERSION, f"{key}_flags"
        )
        self._codes: dict[str, dict[str, Code]] = {}
        self._flags: dict[str, int] = {}
        self._listeners: list[Listener] = []

    @property
    def codes(self) -> Mapping[str, Mapping[str, Code]]:
        """Return the learned codes."""
        return self._codes

    async def async_load(self) -> None:
        """Load the codes and the flags."""
        codes = await self._code_store.async_load()
        if codes is None:
            codes = await Store[Any](
                self._hass, STORAGE_VERSION, LEGACY_CODES_KEY
            ).async_load()
            if codes:
                _LOGGER.warning(
                    "Copied the codes of %s to %s. With several RS-WFIREX4, each one now has "
                    "a copy; remove the ones it does not send with remote.delete_command",
                    LEGACY_CODES_KEY,
                    self._code_store.key,
                )
                await self._code_store.async_save(codes)
        self._codes = codes or {}
        self._flags = await self._flag_store.async_load() or {}

    @callback
    def async_add_listener(self, listener: Listener) -> CALLBACK_TYPE:
        """Call the listener on each added or deleted command. Returns the remover."""
        self._listeners.append(listener)

        @callback
        def remove() -> None:
            self._listeners.remove(listener)

        return remove

    async def async_learn(self) -> str:
        """Wait for an IR signal and return its code, without storing it."""
        return (await self._client.async_learn()).hex()

    async def async_add(self, device: str, command: str, code: Code) -> None:
        """Store a code, replacing the one the command had."""
        added = command not in self._codes.get(device, {})
        self._codes.setdefault(device, {})[command] = code
        await self._code_store.async_save(self._codes)
        if added:
            self._notify(device, command, True)

    async def async_delete(self, device: str, command: str) -> None:
        """Delete a command. Raises KeyError if it was not learned."""
        commands = self._codes[device]
        del commands[command]
        if not commands:
            del self._codes[device]
            if self._flags.pop(device, None) is not None:
                await self._flag_store.async_save(self._flags)
        await self._code_store.async_save(self._codes)
        self._notify(device, command, False)

    async def async_send(self, device: str, command: str) -> str:
        """Send a command and return the code sent. Raises KeyError if not learned."""
        code = self._codes[device][command]
        if isinstance(code, str):
            await self._client.async_send_wave(bytes.fromhex(code))
            return code

        flag = self._flags.get(device, 0)
        await self._client.async_send_wave(bytes.fromhex(code[flag]))
        self._flags[device] = flag ^ 1
        await self._flag_store.async_save(self._flags)
        return code[flag]

    def _notify(self, device: str, command: str, added: bool) -> None:
        for listener in self._listeners:
            listener(device, command, added)
