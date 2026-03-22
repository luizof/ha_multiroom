"""Async TCP client for Multiroom Audio (PMR7) devices."""
from __future__ import annotations

import asyncio
import logging

_LOGGER = logging.getLogger(__name__)


class MultiRoomClient:
    """TCP client for communicating with the multiroom device.

    Protocol: text-based on TCP port 1024.
    Commands: [TNNN COMMAND PARAMS]
    Responses: [RNNN COMMAND ...]
    """

    def __init__(self, host: str, port: int = 1024) -> None:
        self._host = host
        self._port = port
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._transaction_id = 0
        self._lock = asyncio.Lock()

    async def connect(self) -> None:
        """Connect to the device."""
        self._reader, self._writer = await asyncio.wait_for(
            asyncio.open_connection(self._host, self._port),
            timeout=5,
        )
        _LOGGER.debug("Connected to %s:%s", self._host, self._port)

    async def disconnect(self) -> None:
        """Disconnect from the device."""
        if self._writer:
            self._writer.close()
            try:
                await self._writer.wait_closed()
            except Exception:  # noqa: BLE001
                pass
            self._writer = None
            self._reader = None

    @property
    def connected(self) -> bool:
        """Return True if connected."""
        return self._writer is not None and not self._writer.is_closing()

    async def _ensure_connected(self) -> None:
        """Reconnect if needed."""
        if not self.connected:
            await self.connect()

    def _next_tid(self) -> str:
        """Get next transaction ID."""
        self._transaction_id = (self._transaction_id % 999) + 1
        return f"T{self._transaction_id:03d}"

    async def send_command(self, command: str) -> str:
        """Send a command and return the response string."""
        async with self._lock:
            await self._ensure_connected()
            tid = self._next_tid()

            # Send '[' as separate byte, then 'TNNN COMMAND]'
            # This matches the behavior observed in the original app.
            self._writer.write(b"[")
            await self._writer.drain()
            self._writer.write(f"{tid} {command}]".encode("ascii"))
            await self._writer.drain()

            _LOGGER.debug("Sent: [%s %s]", tid, command)

            response = await asyncio.wait_for(self._read_response(), timeout=5)
            _LOGGER.debug("Received: %s", response)
            return response

    async def _read_response(self) -> str:
        """Read a complete [...] response from the device."""
        buf = b""
        while True:
            chunk = await self._reader.read(4096)
            if not chunk:
                raise ConnectionError("Connection closed by device")
            buf += chunk
            text = buf.decode("ascii", errors="ignore")
            start = text.find("[")
            if start == -1:
                continue
            end = text.find("]", start)
            if end != -1:
                return text[start : end + 1]

    # ── High-level commands ─────────────────────────────────────

    async def get_all(self) -> dict:
        """Query full device state. Returns parsed dict."""
        resp = await self.send_command("GETALL")
        return self._parse_getall(resp)

    async def power_on(self) -> None:
        """Turn the device on."""
        await self.send_command("PWRON")

    async def power_off(self) -> None:
        """Turn the device off."""
        await self.send_command("PWROFF")

    async def mute_toggle(self, zone: int) -> bool:
        """Toggle mute for a zone. Returns True if now muted."""
        resp = await self.send_command(f"MUTETOG {zone}")
        # Response: [RNNN MUTETOG zone ON|OFF]
        return resp.rstrip("]").split()[-1] == "ON"

    async def set_volume(self, zone: int, volume: int) -> None:
        """Set absolute volume (0-100) for a zone."""
        volume = max(0, min(100, volume))
        await self.send_command(f"VOLSET {zone} {volume}")

    async def set_source(self, zone: int, source: int) -> None:
        """Set the input source for a zone."""
        await self.send_command(f"INPSET {zone} {source}")

    # ── Response parsing ────────────────────────────────────────

    @staticmethod
    def _parse_getall(response: str) -> dict:
        """Parse GETALL response.

        Format:
        [RNNN GETALL MODEL VERSION POWER PORT X
         <src vol mute x x x x> × 6 zones]
        """
        content = response.strip("[]")
        parts = content.split()

        # RNNN GETALL MODEL VERSION POWER PORT UNKNOWN
        idx = 2
        model = parts[idx]; idx += 1
        version = parts[idx]; idx += 1
        power = parts[idx] == "ON"; idx += 1
        _port = parts[idx]; idx += 1
        _unknown = parts[idx]; idx += 1

        zones: dict[int, dict] = {}
        for zone_num in range(1, 7):
            source = int(parts[idx]); idx += 1
            volume = int(parts[idx]); idx += 1
            muted = parts[idx] == "ON"; idx += 1
            # 4 extra fields per zone (bass/treble/max_vol/unknown)
            extra = parts[idx : idx + 4]; idx += 4
            zones[zone_num] = {
                "source": source,
                "volume": volume,
                "muted": muted,
                "extra": extra,
            }

        return {
            "model": model,
            "version": version,
            "power": power,
            "zones": zones,
        }
