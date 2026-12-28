"""Remote entity of the RS-WFIREX4: sends codes and learns and deletes commands."""

import asyncio
import logging
from collections.abc import Iterable
from itertools import product
from typing import Any

from homeassistant.components.persistent_notification import async_create, async_dismiss
from homeassistant.components.remote import (
    DEFAULT_DELAY_SECS,
    DEFAULT_NUM_REPEATS,
    RemoteEntity,
    RemoteEntityFeature,
    RemoteServiceArgument,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import Wfirex4ConfigEntry, Wfirex4Data
from .commands import Code
from .const import DOMAIN
from .entity import Wfirex4Entity
from .protocol import Wfirex4Error, Wfirex4NothingLearnedError, code_to_wave

_LOGGER = logging.getLogger(__name__)

LEARN_NOTIFICATION_ID = f"{DOMAIN}_learn_command"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Wfirex4ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the remote."""
    async_add_entities([Wfirex4Remote(entry.runtime_data)])


class Wfirex4Remote(Wfirex4Entity, RemoteEntity):
    """Remote of the RS-WFIREX4.

    A command is a code (see protocol.py) or the name of a learned command of the
    remote device given as `device`. While the remote is off, send_command and
    learn_command do nothing.
    """

    _attr_is_on = True
    _attr_supported_features = (
        RemoteEntityFeature.LEARN_COMMAND | RemoteEntityFeature.DELETE_COMMAND
    )

    def __init__(self, data: Wfirex4Data) -> None:
        """Initialize the remote."""
        super().__init__(data, "remote", "Remote")
        self._client = data.client
        self._commands = data.commands
        self._receiver = data.receiver
        self._attr_extra_state_attributes = {}

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the remote on."""
        self._attr_is_on = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the remote off."""
        self._attr_is_on = False
        self.async_write_ha_state()

    async def async_send_command(self, command: Iterable[str], **kwargs: Any) -> None:
        """Send commands, each num_repeats times, delay_secs apart.

        Every command is checked before the first is sent. A failed send stops the
        rest.
        """
        device: str | None = kwargs.get(RemoteServiceArgument.DEVICE)
        repeats: int = kwargs.get(RemoteServiceArgument.NUM_REPEATS, DEFAULT_NUM_REPEATS)
        delay: float = kwargs.get(RemoteServiceArgument.DELAY_SECS, DEFAULT_DELAY_SECS)
        if not self.is_on:
            _LOGGER.warning("remote.send_command canceled: %s is turned off", self.entity_id)
            return

        waves = [(name, self._resolve(name, device)) for name in command]
        sent = False
        try:
            for _, (name, wave) in product(range(repeats), waves):
                if sent:
                    await asyncio.sleep(delay)
                try:
                    if wave is None:
                        code = await self._commands.async_send(device, name)
                    else:
                        await self._client.async_send_wave(wave)
                        code = wave.hex()
                except Wfirex4Error as err:
                    raise HomeAssistantError(
                        translation_domain=DOMAIN,
                        translation_key="send_failed",
                        translation_placeholders={"command": name, "error": str(err)},
                    ) from err
                sent = True
                self._attr_extra_state_attributes["last_command_sent"] = code
        finally:
            if sent:
                self.async_write_ha_state()

    def _resolve(self, name: str, device: str | None) -> bytes | None:
        """Return the waveform of a code, or None for a learned command."""
        try:
            wave = code_to_wave(name)
        except ValueError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_code",
                translation_placeholders={"error": str(err)},
            ) from err
        if wave is not None:
            return wave
        if device is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="device_required",
                translation_placeholders={"command": name},
            )
        if name not in self._commands.codes.get(device, {}):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="command_not_found",
                translation_placeholders={"command": name, "device": device},
            )
        return None

    async def async_learn_command(self, **kwargs: Any) -> None:
        """Learn commands of a remote device, each from one press of its button.

        With `alternative`, each command is learned from two presses and becomes a
        toggle command. A command that nothing was learned for is skipped and
        reported once the others are done. The signals also reach the infrared
        receiver.
        """
        device: str | None = kwargs.get(RemoteServiceArgument.DEVICE)
        names: list[str] = kwargs.get(RemoteServiceArgument.COMMAND, [])
        alternative: bool = kwargs.get(RemoteServiceArgument.ALTERNATIVE, False)
        if not self.is_on:
            _LOGGER.warning("remote.learn_command canceled: %s is turned off", self.entity_id)
            return
        if not device or not names:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="learn_requires_device"
            )

        failed: list[tuple[str, Wfirex4NothingLearnedError]] = []
        for name in names:
            try:
                code: Code = await self._async_learn(name)
                if alternative:
                    code = [code, await self._async_learn(name)]
            except Wfirex4NothingLearnedError as err:
                failed.append((name, err))
                continue
            except Wfirex4Error as err:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="learn_failed",
                    translation_placeholders={"commands": name, "error": str(err)},
                ) from err
            await self._commands.async_add(device, name, code)

        if failed:
            error = failed[0][1]
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="learn_failed",
                translation_placeholders={
                    "commands": ", ".join(name for name, _ in failed),
                    "error": str(error),
                },
            ) from error

    async def _async_learn(self, name: str) -> str:
        async_create(
            self.hass,
            f"Press the '{name}' button.",
            title="Learn command",
            notification_id=LEARN_NOTIFICATION_ID,
        )
        try:
            code = (await self._receiver.async_receive()).hex()
        finally:
            async_dismiss(self.hass, notification_id=LEARN_NOTIFICATION_ID)
        self._attr_extra_state_attributes["last_learn"] = code
        self.async_write_ha_state()
        return code

    async def async_delete_command(self, **kwargs: Any) -> None:
        """Delete learned commands of a remote device."""
        device: str | None = kwargs.get(RemoteServiceArgument.DEVICE)
        missing: list[str] = []
        for name in kwargs[RemoteServiceArgument.COMMAND]:
            if name in self._commands.codes.get(device, {}):
                await self._commands.async_delete(device, name)
            else:
                missing.append(name)
        if missing:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="command_not_found",
                translation_placeholders={
                    "command": ", ".join(missing),
                    "device": str(device),
                },
            )
