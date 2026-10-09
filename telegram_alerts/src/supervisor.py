"""Decide which channels the web-preview fallback must cover, and tell the admin when that changes.

- Telethon connected and authorized: fallback covers only channels the account has not joined.
- Telethon disconnected longer than `grace_seconds`, or the session expired: fallback covers all channels.
Telethon comes back automatically (listener reconnect loop); the fallback then shrinks again.
"""
from __future__ import annotations

import asyncio
import logging
import time

log = logging.getLogger(__name__)


class Supervisor:
    def __init__(self, *, listener, fallback, channels: list[str], alert_admin, grace_seconds: float = 20.0,
                 check_seconds: float = 2.0, clock=time.monotonic):
        self.listener = listener
        self.fallback = fallback
        self.channels = list(channels)
        self.alert_admin = alert_admin
        self.grace = grace_seconds
        self.check_seconds = check_seconds
        self.clock = clock
        self.down_since: float | None = None
        self.mode = "telethon"     # telethon | fallback

    def desired(self) -> tuple[set[str], str]:
        """Channels for the fallback and the reason."""
        if self.listener.session_expired:
            configured = getattr(self.listener, "configured", True)
            return set(self.channels), "Telethon 세션 만료" if configured else "Telethon 미설정"
        if self.listener.connected.is_set():
            self.down_since = None
            return set(self.listener.not_joined), ""
        if self.down_since is None:
            self.down_since = self.clock()
        if self.clock() - self.down_since >= self.grace:
            return set(self.channels), f"Telethon 연결 끊김 {int(self.clock() - self.down_since)}초"
        return set(self.listener.not_joined), ""

    async def step(self) -> None:
        channels, reason = self.desired()
        self.fallback.set_channels(channels)
        full = channels >= set(self.channels) and reason
        if full and self.mode == "telethon":
            self.mode = "fallback"
            await self.alert_admin(f"↘ 웹 미리보기 보조 수집으로 전환 ({reason}). 15초 간격 폴링이라 지연이 늘어납니다.")
        elif not full and self.mode == "fallback":
            self.mode = "telethon"
            await self.alert_admin("↗ Telethon 실시간 수집 복구. 보조 수집을 멈춥니다.")

    async def run(self) -> None:
        while True:
            try:
                await self.step()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning("supervisor step failed: %s", type(exc).__name__)
            await asyncio.sleep(self.check_seconds)
