"""Fixtures of the tests."""

from collections.abc import AsyncGenerator

import pytest

from .common import MockDevice


@pytest.fixture
async def mock_device(socket_enabled: None) -> AsyncGenerator[MockDevice]:
    """Return a running simulated device."""
    mock = MockDevice()
    await mock.start()
    yield mock
    await mock.stop()
