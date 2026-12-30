"""TCP client for one RS-WFIREX4 device."""

import asyncio
import logging

from .const import PORT
from .protocol import (
    CMD_LEARN,
    CMD_SENSOR,
    SensorReading,
    Wfirex4Error,
    build_frame,
    build_send_frame,
    frame_size,
    parse_learn_response,
    parse_send_response,
    parse_sensor_response,
)

_LOGGER = logging.getLogger(__name__)

CONNECT_TIMEOUT = 4.0
READ_TIMEOUT = 4.0
# The device answers a learn command after about 30 s without a signal.
LEARN_TIMEOUT = 60.0


class Wfirex4ConnectionError(Wfirex4Error):
    """Raised when the device cannot be reached or does not answer in time."""


class Wfirex4Client:
    """Send commands to one device, one at a time.

    The device does not handle concurrent commands well: a command that arrives while
    it is learning aborts the learning. Every platform of a device therefore goes
    through one client, whose lock serializes the commands.
    """

    def __init__(self, host: str, port: int = PORT) -> None:
        """Initialize the client."""
        self.host = host
        self.port = port
        self._lock = asyncio.Lock()

    async def async_fetch_sensor(self) -> SensorReading:
        """Return the readings of the built-in sensors."""
        return parse_sensor_response(
            await self._async_request(build_frame(bytes([CMD_SENSOR])))
        )

    async def async_send_wave(self, wave: bytes) -> None:
        """Send an IR waveform."""
        parse_send_response(await self._async_request(build_send_frame(wave)))

    async def async_learn(self, sent: asyncio.Future[None]) -> bytes:
        """Wait for an IR signal and return its waveform.

        ``sent`` is resolved once the learn command is sent.
        """
        return parse_learn_response(
            await self._async_request(
                build_frame(bytes([CMD_LEARN])), read_timeout=LEARN_TIMEOUT, sent=sent
            )
        )

    async def _async_request(
        self,
        frame: bytes,
        *,
        read_timeout: float = READ_TIMEOUT,
        sent: asyncio.Future[None] | None = None,
    ) -> bytes:
        """Send a frame and return the response frame."""
        async with self._lock:
            try:
                return await self._async_exchange(frame, read_timeout, sent)
            except (OSError, TimeoutError) as err:
                raise Wfirex4ConnectionError(
                    f"No response from {self.host}:{self.port}: "
                    f"{str(err) or type(err).__name__}"
                ) from err

    async def _async_exchange(
        self, frame: bytes, read_timeout: float, sent: asyncio.Future[None] | None
    ) -> bytes:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(self.host, self.port), timeout=CONNECT_TIMEOUT
        )
        try:
            writer.write(frame)
            await writer.drain()
            if sent is not None:
                sent.set_result(None)

            # Read one response frame; the device may keep the connection open.
            data = b""
            while (size := frame_size(data)) is None or len(data) < size:
                chunk = await asyncio.wait_for(reader.read(1024), timeout=read_timeout)
                if not chunk:
                    break
                data += chunk
            if not data:
                raise Wfirex4ConnectionError(
                    f"{self.host}:{self.port} closed the connection without an answer"
                )
            return data
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except OSError as err:
                _LOGGER.debug(
                    "Error closing connection to %s:%s: %s", self.host, self.port, err
                )
