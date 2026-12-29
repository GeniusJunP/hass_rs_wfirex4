"""Tests for talking to the device over TCP."""

import asyncio

import pytest

from custom_components.rs_wfirex4.client import READ_TIMEOUT, Wfirex4Client
from custom_components.rs_wfirex4.protocol import CMD_LEARN, build_frame, frame_size

from .common import HOST, PORT, sensor_payload


@pytest.fixture
async def serve(socket_enabled: None):
    """Serve a handler of one request on the device port for the test."""
    servers: list[asyncio.Server] = []

    async def start(handler) -> None:
        async def handle(reader, writer):
            data = await reader.readexactly(3)
            await reader.readexactly(frame_size(data) - 3)
            await handler(writer)

        servers.append(await asyncio.start_server(handle, HOST, PORT))

    yield start
    for server in servers:
        server.close()
        await server.wait_closed()


async def test_answer_in_pieces_on_a_connection_kept_open_is_read(serve) -> None:
    keep_open = asyncio.Event()

    async def handler(writer):
        for byte in build_frame(sensor_payload(temperature=21.3)):
            writer.write(bytes([byte]))
            await writer.drain()
            await asyncio.sleep(0.001)
        await keep_open.wait()
        writer.close()

    await serve(handler)
    try:
        reading = await asyncio.wait_for(Wfirex4Client(HOST).async_fetch_sensor(), 2)
    finally:
        keep_open.set()

    assert reading.temperature == 21.3


async def test_requests_reach_the_device_one_at_a_time(serve) -> None:
    # A request that arrives while the device learns aborts the learning.
    open_connections = 0
    most = 0

    async def handler(writer):
        nonlocal open_connections, most
        open_connections += 1
        most = max(most, open_connections)
        await asyncio.sleep(0.05)
        writer.write(build_frame(sensor_payload()))
        await writer.drain()
        open_connections -= 1
        writer.close()

    await serve(handler)
    client = Wfirex4Client(HOST)
    await asyncio.gather(*(client.async_fetch_sensor() for _ in range(4)))

    assert most == 1


async def test_learning_outlasts_the_read_timeout_of_other_requests(serve) -> None:
    # The device listens for about 30 s; this waits past the read timeout only.
    async def handler(writer):
        await asyncio.sleep(READ_TIMEOUT + 0.5)
        writer.write(build_frame(bytes([CMD_LEARN, 0, 0, 0, 1, 0x20])))
        await writer.drain()
        writer.close()

    await serve(handler)

    sent = asyncio.get_running_loop().create_future()
    assert await Wfirex4Client(HOST).async_learn(sent) == b"\x20"
