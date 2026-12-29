"""Tests for what depends on the order of tasks, which Home Assistant does not set."""

import asyncio

import pytest

from custom_components.rs_wfirex4.receiver import Wfirex4Receiver, Wfirex4StoppedError


class FakeClient:
    """Sends the learn command, and answers when the test sets the result."""

    def __init__(self) -> None:
        self.answer: asyncio.Future[bytes] = asyncio.get_running_loop().create_future()

    async def async_learn(self, sent: asyncio.Future[None]) -> bytes:
        await asyncio.sleep(0)
        sent.set_result(None)
        return await self.answer


@pytest.fixture
async def client() -> FakeClient:
    return FakeClient()


@pytest.fixture
def receiver(client: FakeClient) -> Wfirex4Receiver:
    return Wfirex4Receiver(client, asyncio.create_task)


def record(receiver: Wfirex4Receiver) -> list:
    """Record each call of a listener, with whether the window was open."""
    calls: list = []
    receiver.async_add_listener(
        lambda wave: calls.append((wave, receiver.window_ends_at is not None))
    )
    return calls


async def test_signal_reaches_the_listeners_before_the_window_closes(
    client: FakeClient, receiver: Wfirex4Receiver
) -> None:
    # A receiver in single mode, such as HAIR's, takes a window closed first as
    # a window without a signal.
    calls = record(receiver)
    task = await receiver.async_listen()

    client.answer.set_result(b"\x20\x11")
    await task

    assert calls == [(None, True), (b"\x20\x11", True), (None, False)]


async def test_stop_before_the_learn_task_runs_ends_listening(
    receiver: Wfirex4Receiver,
) -> None:
    calls = record(receiver)
    listen = asyncio.create_task(receiver.async_listen())
    await asyncio.sleep(0)  # async_listen has made the learn task, which has not run

    receiver.async_stop()

    with pytest.raises(Wfirex4StoppedError):
        await listen
    assert not receiver.listening
    assert calls == [(None, False)]
