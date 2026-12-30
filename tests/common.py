"""A simulated device, and config entries of it."""

import asyncio

from homeassistant.config_entries import SOURCE_DHCP
from homeassistant.const import CONF_HOST, CONF_MAC, CONF_NAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo
from pytest_homeassistant.common import MockConfigEntry

from custom_components.rs_wfirex4.const import CONF_MODEL, DEFAULT_OPTIONS, DOMAIN
from custom_components.rs_wfirex4.protocol import (
    CMD_LEARN,
    CMD_SEND,
    CMD_SENSOR,
    build_frame,
    frame_size,
)

MAC = "00:1c:c2:00:00:01"
HOST = "127.0.0.1"
# The port of the device, written out so that a changed port fails the tests.
PORT = 60001

# What Home Assistant shows for each failure, which drops a final period.
NOT_RESPONDING = (
    f"The device at {HOST} is not responding. Check its power and Wi-Fi connection"
)
INVALID_RESPONSE = f"The device at {HOST} sent an invalid response"
REFUSED = f"The device at {HOST} refused the IR command"


def sensor_payload(
    temperature: float = 22.4, humidity: float = 45.6, light: int = 120
) -> bytes:
    """Return the payload of a sensor response, with the stability at 255."""
    return (
        bytes([CMD_SENSOR, 0])
        + round(humidity * 10).to_bytes(2, "big")
        + round(temperature * 10).to_bytes(2, "big", signed=True)
        + light.to_bytes(2, "big")
        + bytes([255])
    )


class MockDevice:
    """Answers sensor, send and learn commands on 127.0.0.1:60001."""

    def __init__(self) -> None:
        self.sensor = sensor_payload()
        # The next sensor requests to close without an answer.
        self.missed_sensor_requests = 0
        # Cleared to hold back the sensor responses, which keeps the device busy.
        self.answer_sensor = asyncio.Event()
        self.answer_sensor.set()
        # The status to answer a send with; None closes without an answer.
        self.send_status: int | None = 0
        self.waves: list[bytes] = []
        self.learn_requests = 0
        self.learning = asyncio.Event()
        self.learn_closed = asyncio.Event()
        self._learn_answer: asyncio.Future[bytes] | None = None
        self._server: asyncio.Server | None = None

    async def start(self) -> None:
        self._server = await asyncio.start_server(self._handle, HOST, PORT)

    async def stop(self) -> None:
        # A response held back would keep the server from closing.
        self.answer_sensor.set()
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

    def answer_learn(self, wave: bytes | None) -> None:
        """Answer the pending learn command with a signal, or as an empty window."""
        status, wave = (0, wave) if wave is not None else (7, b"")
        self._learn_answer.set_result(
            build_frame(bytes([CMD_LEARN, status, 0]) + len(wave).to_bytes(2, "big") + wave)
        )

    def drop_learn(self) -> None:
        """Close the connection of the pending learn command without an answer."""
        self._learn_answer.set_result(b"")

    async def _handle(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        data = await reader.readexactly(3)
        payload = (data + await reader.readexactly(frame_size(data) - 3))[3:-1]
        if payload[0] == CMD_SENSOR:
            await self.answer_sensor.wait()
            if self.missed_sensor_requests:
                self.missed_sensor_requests -= 1
            else:
                writer.write(build_frame(self.sensor))
        elif payload[0] == CMD_SEND:
            self.waves.append(payload[4 : 4 + int.from_bytes(payload[2:4], "big")])
            if self.send_status is not None:
                writer.write(build_frame(bytes([CMD_SEND, self.send_status])))
        elif payload[0] == CMD_LEARN:
            self.learn_requests += 1
            self._learn_answer = asyncio.get_running_loop().create_future()
            self.learning.set()
            closed = asyncio.ensure_future(reader.read(1))
            await asyncio.wait(
                (self._learn_answer, closed), return_when=asyncio.FIRST_COMPLETED
            )
            self.learning.clear()
            if self._learn_answer.done():
                writer.write(self._learn_answer.result())
                closed.cancel()
            else:
                self.learn_closed.set()
        await writer.drain()
        writer.close()


def mock_entry(
    model: str | None = "RS-WFIREX4",
    options: dict[str, object] | None = None,
    **data: str,
) -> MockConfigEntry:
    """Return a config entry of the simulated device."""
    entry_data = {CONF_HOST: HOST, CONF_MAC: MAC, CONF_NAME: "Test", **data}
    if model is not None:
        entry_data[CONF_MODEL] = model
    return MockConfigEntry(
        domain=DOMAIN,
        title=entry_data[CONF_NAME],
        unique_id=entry_data[CONF_MAC].replace(":", ""),
        data=entry_data,
        options={**DEFAULT_OPTIONS, **(options or {})},
        version=1,
        minor_version=3,
    )


async def setup_entry(hass: HomeAssistant, entry: MockConfigEntry) -> MockConfigEntry:
    """Add the entry and set up the integration."""
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def discover(hass: HomeAssistant, hostname: str = "wfirexu"):
    """Report the simulated device to the integration as DHCP would."""
    return await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_DHCP},
        data=DhcpServiceInfo(ip=HOST, hostname=hostname, macaddress=MAC.replace(":", "")),
    )
