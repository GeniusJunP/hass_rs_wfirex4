"""Listening for IR signals with the learn command of one RS-WFIREX4."""

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from .protocol import Wfirex4Error

if TYPE_CHECKING:
    from .client import Wfirex4Client

# The device answers a learn command after about this long without a signal.
WINDOW = timedelta(seconds=10)

# Called with each waveform received, and with None when listening starts or ends
# or the capture switch changes.
type Listener = Callable[[bytes | None], None]


class Wfirex4BusyError(Wfirex4Error):
    """Raised when the device is already listening."""


class Wfirex4StoppedError(Wfirex4Error):
    """Raised when listening was stopped before a signal arrived."""


class Wfirex4Receiver:
    """Listen for one IR signal at a time, and pass every signal to the listeners.

    The device listens while it answers a learn command, until it hears a signal
    or about WINDOW has passed.
    """

    def __init__(self, client: "Wfirex4Client") -> None:
        """Initialize the receiver."""
        self._client = client
        self._task: asyncio.Task[bytes] | None = None
        self.window_ends_at: datetime | None = None
        # The entity id of the switch that makes the device listen, while it is added.
        self.capture_switch: str | None = None
        self._listeners: list[Listener] = []

    @property
    def listening(self) -> bool:
        """Return whether the device is listening."""
        return self._task is not None

    def async_add_listener(self, listener: Listener) -> Callable[[], None]:
        """Add a listener. Returns the remover."""
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    async def async_receive(self) -> bytes:
        """Listen and return the waveform of the signal heard.

        Raises Wfirex4NothingLearnedError when the window passes without a signal,
        and Wfirex4StoppedError when async_stop ends it first.
        """
        if self._task is not None:
            raise Wfirex4BusyError("The device is already listening")
        self._task = task = asyncio.create_task(self._client.async_learn())
        self.window_ends_at = datetime.now(UTC) + WINDOW
        self._notify(None)
        try:
            wave = await task
            # Before the window closes, so that a receiver in single mode gets it.
            self._notify(wave)
            return wave
        except asyncio.CancelledError:
            if asyncio.current_task().cancelling():
                raise
            raise Wfirex4StoppedError("Listening was stopped") from None
        finally:
            self._task = None
            self.window_ends_at = None
            self._notify(None)

    def async_set_capture_switch(self, entity_id: str | None) -> None:
        """Set the entity id of the switch that makes the device listen."""
        self.capture_switch = entity_id
        self._notify(None)

    def async_stop(self) -> None:
        """Stop listening."""
        if self._task is not None:
            self._task.cancel()

    def _notify(self, wave: bytes | None) -> None:
        for listener in self._listeners:
            listener(wave)
