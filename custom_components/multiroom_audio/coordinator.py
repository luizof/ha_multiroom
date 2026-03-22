"""Data coordinator for Multiroom Audio."""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)

from .client import MultiRoomClient
from .const import DOMAIN, SCAN_INTERVAL_SECONDS

_LOGGER = logging.getLogger(__name__)


class MultiRoomCoordinator(DataUpdateCoordinator[dict]):
    """Coordinator that polls the multiroom device via GETALL."""

    def __init__(self, hass: HomeAssistant, client: MultiRoomClient) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=SCAN_INTERVAL_SECONDS),
        )
        self.client = client

    async def _async_update_data(self) -> dict:
        """Fetch data from the device."""
        try:
            return await self.client.get_all()
        except (ConnectionError, asyncio.TimeoutError, OSError):
            _LOGGER.debug("Connection lost, attempting reconnect")
            try:
                await self.client.disconnect()
                await self.client.connect()
                return await self.client.get_all()
            except Exception as err:
                raise UpdateFailed(
                    f"Error communicating with device: {err}"
                ) from err
