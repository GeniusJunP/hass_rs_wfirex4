"""Fixtures of the tests, and the check for deprecated Home Assistant APIs."""

import logging
from collections.abc import AsyncGenerator

import pytest


class DeprecationHandler(logging.Handler):
    """Collect the warnings about deprecated uses in the integration.

    Home Assistant logs them, some while the integration is imported, so that no
    test fails until the API is removed.
    """

    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.messages: set[str] = set()

    def emit(self, record: logging.LogRecord) -> None:
        message = record.getMessage()
        if "rs_wfirex4" in record.name + message and (
            "deprecated" in message or "will stop working" in message
        ):
            self.messages.add(message)


deprecations = DeprecationHandler()
logging.getLogger().addHandler(deprecations)

# After the handler, since it imports the integration.
from .common import MockDevice  # noqa: E402


def pytest_sessionfinish(session: pytest.Session) -> None:
    """Fail the run if the integration used a deprecated API."""
    if deprecations.messages and session.exitstatus == pytest.ExitCode.OK:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    """Show the deprecated uses."""
    if deprecations.messages:
        terminalreporter.section("deprecated Home Assistant APIs", red=True)
        for message in sorted(deprecations.messages):
            terminalreporter.line(message)


@pytest.fixture
async def mock_device(socket_enabled: None) -> AsyncGenerator[MockDevice]:
    """Return a running simulated device."""
    mock = MockDevice()
    await mock.start()
    yield mock
    await mock.stop()
