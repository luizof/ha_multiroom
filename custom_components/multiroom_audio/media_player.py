"""Media player entities for Multiroom Audio zones."""
from __future__ import annotations

import logging

from homeassistant.components.media_player import (
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .client import MultiRoomClient
from .const import DOMAIN, NUM_ZONES, SOURCE_LIST
from .coordinator import MultiRoomCoordinator

_LOGGER = logging.getLogger(__name__)

# Reverse lookup: name -> id
_SOURCE_NAME_TO_ID = {v: k for k, v in SOURCE_LIST.items()}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up media player entities for each zone."""
    data = hass.data[DOMAIN][entry.entry_id]
    coordinator: MultiRoomCoordinator = data["coordinator"]
    client: MultiRoomClient = data["client"]
    name_prefix = entry.data.get(CONF_NAME, "Multiroom")

    async_add_entities(
        MultiRoomZone(coordinator, client, entry, zone, name_prefix)
        for zone in range(1, NUM_ZONES + 1)
    )


class MultiRoomZone(CoordinatorEntity[MultiRoomCoordinator], MediaPlayerEntity):
    """A single zone of the multiroom system."""

    _attr_has_entity_name = True
    _attr_supported_features = (
        MediaPlayerEntityFeature.VOLUME_SET
        | MediaPlayerEntityFeature.VOLUME_MUTE
        | MediaPlayerEntityFeature.VOLUME_STEP
        | MediaPlayerEntityFeature.TURN_ON
        | MediaPlayerEntityFeature.TURN_OFF
        | MediaPlayerEntityFeature.SELECT_SOURCE
    )
    _attr_source_list = list(SOURCE_LIST.values())

    def __init__(
        self,
        coordinator: MultiRoomCoordinator,
        client: MultiRoomClient,
        entry: ConfigEntry,
        zone: int,
        name_prefix: str,
    ) -> None:
        super().__init__(coordinator)
        self._client = client
        self._zone = zone
        self._attr_unique_id = f"{entry.entry_id}_zone_{zone}"
        self._attr_name = f"{name_prefix} Zona {zone}"
        self._entry = entry

    # ── Properties ──────────────────────────────────────────────

    @property
    def _zone_data(self) -> dict | None:
        """Get current zone data from coordinator."""
        if self.coordinator.data and "zones" in self.coordinator.data:
            return self.coordinator.data["zones"].get(self._zone)
        return None

    @property
    def device_info(self):
        """Group all zones under one device."""
        model = "Multiroom Audio"
        version = None
        if self.coordinator.data:
            model = self.coordinator.data.get("model", model)
            version = self.coordinator.data.get("version")
        return {
            "identifiers": {(DOMAIN, self._entry.entry_id)},
            "name": model,
            "manufacturer": "PMR",
            "model": model,
            "sw_version": version,
        }

    @property
    def state(self) -> MediaPlayerState | None:
        if not self.coordinator.data:
            return None
        if not self.coordinator.data.get("power"):
            return MediaPlayerState.OFF
        zone = self._zone_data
        if zone and zone.get("muted"):
            return MediaPlayerState.IDLE
        return MediaPlayerState.ON

    @property
    def volume_level(self) -> float | None:
        zone = self._zone_data
        if zone:
            return zone["volume"] / 100.0
        return None

    @property
    def is_volume_muted(self) -> bool | None:
        zone = self._zone_data
        if zone:
            return zone["muted"]
        return None

    @property
    def source(self) -> str | None:
        zone = self._zone_data
        if zone:
            return SOURCE_LIST.get(zone["source"], f"Input {zone['source']}")
        return None

    # ── Commands ────────────────────────────────────────────────

    async def async_turn_on(self) -> None:
        await self._client.power_on()
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self) -> None:
        await self._client.power_off()
        await self.coordinator.async_request_refresh()

    async def async_set_volume_level(self, volume: float) -> None:
        await self._client.set_volume(self._zone, round(volume * 100))
        await self.coordinator.async_request_refresh()

    async def async_mute_volume(self, mute: bool) -> None:
        zone = self._zone_data
        if zone and zone["muted"] != mute:
            await self._client.mute_toggle(self._zone)
            await self.coordinator.async_request_refresh()

    async def async_volume_up(self) -> None:
        zone = self._zone_data
        if zone:
            await self._client.set_volume(self._zone, min(100, zone["volume"] + 2))
            await self.coordinator.async_request_refresh()

    async def async_volume_down(self) -> None:
        zone = self._zone_data
        if zone:
            await self._client.set_volume(self._zone, max(0, zone["volume"] - 2))
            await self.coordinator.async_request_refresh()

    async def async_select_source(self, source: str) -> None:
        src_id = _SOURCE_NAME_TO_ID.get(source)
        if src_id is not None:
            await self._client.set_source(self._zone, src_id)
            await self.coordinator.async_request_refresh()
