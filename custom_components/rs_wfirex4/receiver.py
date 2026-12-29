"""Listening for IR signals with the learn command of one RS-WFIREX4."""

import asyncio
from collections.abc import Callable, Coroutine
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from .protocol import Wfirex4Error

if TYPE_CHECKING:
    from .client import Wfirex4Client

# The device answers a learn command after about this long without a signal: in
# six windows of an RS-WFIREXU, the switch was on for 29.48-29.52 s.
WINDOW = timedelta(seconds=30)

# Called with each waveform received, and with None when the window opens or
# closes or the capture switch changes.
type Listener = Callable[[bytes | None], None]
# Starts a task, such as one Home Assistant tracks and cancels with the entry.
type TaskFactory = Callable[[Coroutine[None, None, bytes]], asyncio.Task[bytes]]


class Wfirex4StoppedError(Wfirex4Error):
    """Raised when listening was stopped before a signal arrived."""


class Wfirex4Receiver:
    """Listen for one IR signal at a time, and pass every signal to the listeners.

    The device listens while it answers a learn command, until it hears a signal
    or about WINDOW has passed.
    """

    def __init__(self, client: "Wfirex4Client", create_task: TaskFactory) -> None:
        """Initialize the receiver."""
        self._client = client
        self._create_task = create_task
        self._task: asyncio.Task[bytes] | None = None
        # Set while the window is open, from the time the learn command was sent.
        self.window_ends_at: datetime | None = None
        # The entity id of the switch that makes the device listen, while it is added.
        self.capture_switch: str | None = None
        self._listeners: list[Listener] = []

    @property
    def listening(self) -> bool:
        """Return whether a learn command is being sent or answered."""
        return self._task is not None

    def async_add_listener(self, listener: Listener) -> Callable[[], None]:
        """Add a listener. Returns the remover."""
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    async def async_listen(self) -> asyncio.Task[bytes]:
        """Send the learn command, and return the task that gives what is heard.

        Raises the error if the command cannot be sent, and Wfirex4StoppedError if
        async_stop ends listening before. The task raises
        Wfirex4NothingLearnedError when the window passes without a signal, and
        Wfirex4StoppedError when async_stop ends it.
        """
        if self._task is not None:
            raise RuntimeError("The device is already listening")
        sent = asyncio.get_running_loop().create_future()
        sent.add_done_callback(self._on_sent)
        self._task = task = self._create_task(self._async_learn(sent))
        # On the task rather than in it: a task cancelled before it starts runs
        # none of its code.
        task.add_done_callback(self._on_done)
        await asyncio.wait((sent, task), return_when=asyncio.FIRST_COMPLETED)
        if not sent.done():
            if task.cancelled():
                raise Wfirex4StoppedError("Listening was stopped")
            await task
        return task

    async def _async_learn(self, sent: asyncio.Future[None]) -> bytes:
        try:
            wave = await self._client.async_learn(sent)
        except asyncio.CancelledError:
            raise Wfirex4StoppedError("Listening was stopped") from None
        # Before the window closes, so that a receiver in single mode gets it.
        self._notify(wave)
        return wave

    def _on_done(self, _: asyncio.Task[bytes]) -> None:
        self._task = None
        self.window_ends_at = None
        self._notify(None)

    def _on_sent(self, _: asyncio.Future[None]) -> None:
        self.window_ends_at = datetime.now(UTC) + WINDOW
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
