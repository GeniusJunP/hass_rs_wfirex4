"""Tests for listening for IR signals."""

import asyncio

import pytest
from rs_wfirex4.protocol import Wfirex4NothingLearnedError
from rs_wfirex4.receiver import Wfirex4BusyError, Wfirex4Receiver, Wfirex4StoppedError


class FakeClient:
    """Answers the learn command when the test sets the result."""

    def __init__(self):
        self.answer = asyncio.get_running_loop().create_future()

    async def async_learn(self):
        return await self.answer


def listen(test):
    """Run the test with a receiver and the calls its listener got."""

    def run():
        async def main():
            client = FakeClient()
            receiver = Wfirex4Receiver(client)
            calls = []
            receiver.async_add_listener(
                lambda wave: calls.append((wave, receiver.listening))
            )
            await test(client, receiver, calls)

        asyncio.run(main())

    return run


@listen
async def test_received_signal_reaches_the_listener_before_the_window_closes(
    client, receiver, calls
):
    receive = asyncio.create_task(receiver.async_receive())
    await asyncio.sleep(0)
    assert receiver.listening
    assert receiver.window_ends_at is not None

    client.answer.set_result(b"\x20\x11")

    assert await receive == b"\x20\x11"
    assert calls == [(None, True), (b"\x20\x11", True), (None, False)]
    assert not receiver.listening
    assert receiver.window_ends_at is None


@listen
async def test_second_listen_while_listening_is_refused(client, receiver, calls):
    receive = asyncio.create_task(receiver.async_receive())
    await asyncio.sleep(0)

    with pytest.raises(Wfirex4BusyError):
        await receiver.async_receive()

    client.answer.set_result(b"\x20")
    await receive


@listen
async def test_stop_ends_the_window(client, receiver, calls):
    receive = asyncio.create_task(receiver.async_receive())
    await asyncio.sleep(0)

    receiver.async_stop()

    with pytest.raises(Wfirex4StoppedError):
        await receive
    assert calls == [(None, True), (None, False)]


@listen
async def test_cancelling_the_caller_is_not_a_stop(client, receiver, calls):
    receive = asyncio.create_task(receiver.async_receive())
    await asyncio.sleep(0)

    receive.cancel()

    with pytest.raises(asyncio.CancelledError):
        await receive
    assert not receiver.listening


@listen
async def test_window_without_signal_raises_and_closes(client, receiver, calls):
    receive = asyncio.create_task(receiver.async_receive())
    await asyncio.sleep(0)

    client.answer.set_exception(Wfirex4NothingLearnedError("status 07"))

    with pytest.raises(Wfirex4NothingLearnedError):
        await receive
    assert calls == [(None, True), (None, False)]


@listen
async def test_capture_switch_change_reaches_the_listener(client, receiver, calls):
    receiver.async_set_capture_switch("switch.ir_listen")

    assert receiver.capture_switch == "switch.ir_listen"
    assert calls == [(None, False)]
