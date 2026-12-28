"""Polling of the built-in sensors of one RS-WFIREX4."""

import asyncio
import logging
from dataclasses import replace
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import Wfirex4Client
from .const import CONF_HUMI_OFFSET, CONF_TEMP_OFFSET
from .protocol import SensorReading, Wfirex4Error

_LOGGER = logging.getLogger(__name__)

# The waits before the retries within one update, so that one missed response does
# not make the sensors unavailable until the next update.
RETRY_DELAYS = (0.5, 1.0)


class Wfirex4Coordinator(DataUpdateCoordinator[SensorReading]):
    """Poll the sensors and apply the offsets of the options."""

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, client: Wfirex4Client
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=entry.title,
            update_interval=timedelta(seconds=entry.options[CONF_SCAN_INTERVAL]),
        )
        self._client = client
        self._temp_offset: float = entry.options[CONF_TEMP_OFFSET]
        self._humi_offset: float = entry.options[CONF_HUMI_OFFSET]

    async def _async_update_data(self) -> SensorReading:
        for delay in RETRY_DELAYS:
            try:
                return self._calibrate(await self._client.async_fetch_sensor())
            except Wfirex4Error as err:
                _LOGGER.debug("Retrying in %s s: %s", delay, err)
                await asyncio.sleep(delay)
        try:
            return self._calibrate(await self._client.async_fetch_sensor())
        except Wfirex4Error as err:
            raise UpdateFailed(str(err)) from err

    def _calibrate(self, reading: SensorReading) -> SensorReading:
        return replace(
            reading,
            temperature=reading.temperature + self._temp_offset,
            humidity=round(reading.humidity + self._humi_offset),
        )
