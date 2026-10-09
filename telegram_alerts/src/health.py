"""Health checks during CME trading hours: silent channels, repeated delivery or collection errors."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

log = logging.getLogger(__name__)
ET = ZoneInfo("America/New_York")


def cme_open(now: datetime) -> bool:
    """CME Globex: Sunday 18:00 ET to Friday 17:00 ET, with a daily 17:00-18:00 ET break."""
    et = now.astimezone(ET)
    weekday, hour = et.weekday(), et.hour
    if weekday == 5:                         # Saturday
        return False
    if weekday == 6:                         # Sunday: opens 18:00
        return hour >= 18
    if weekday == 4 and hour >= 17:          # Friday: closes 17:00
        return False
    return hour != 17                        # daily maintenance break


class HealthMonitor:
    def __init__(self, *, pipeline, storage, listener, alert_admin, quiet_minutes: dict[str, int | None],
                 all_quiet_minutes: int = 30, dead_letter_threshold: int = 3,
                 clock=lambda: datetime.now(timezone.utc)):
        self.pipeline = pipeline
        self.storage = storage
        self.listener = listener
        self.alert_admin = alert_admin
        self.quiet = {c: m for c, m in quiet_minutes.items()}
        self.all_quiet = timedelta(minutes=all_quiet_minutes)
        self.dead_letter_threshold = dead_letter_threshold
        self.clock = clock
        self.started = clock()
        self.alerted: set[str] = set()
        self.last_dead_alert: datetime | None = None

    def _last_seen(self, channel: str) -> datetime:
        return self.pipeline.last_seen.get(channel, self.started)

    async def check(self) -> list[str]:
        now = self.clock()
        messages = []
        if cme_open(now):
            for channel, minutes in self.quiet.items():
                if not minutes:
                    continue
                quiet = now - self._last_seen(channel)
                key = f"quiet:{channel}"
                if quiet >= timedelta(minutes=minutes) and key not in self.alerted:
                    self.alerted.add(key)
                    messages.append(f"⚠️ @{channel} {int(quiet.total_seconds() // 60)}분째 새 글 없음 (기준 {minutes}분)")
                elif quiet < timedelta(minutes=minutes):
                    self.alerted.discard(key)
            core = list(self.quiet)
            if core and all(now - self._last_seen(c) >= self.all_quiet for c in core):
                if "all_quiet" not in self.alerted:
                    self.alerted.add("all_quiet")
                    messages.append(f"🚨 핵심 채널 {len(core)}개 모두 {int(self.all_quiet.total_seconds() // 60)}분 이상 "
                                    "조용합니다. 수집이 멈췄을 가능성이 큽니다.")
            else:
                self.alerted.discard("all_quiet")
        since = (now - timedelta(minutes=10)).isoformat()
        async with self.storage.db.execute("SELECT COUNT(*) FROM dead_letter WHERE at >= ?", (since,)) as cur:
            dead = (await cur.fetchone())[0]
        cooled = self.last_dead_alert is None or now - self.last_dead_alert >= timedelta(minutes=30)
        if dead >= self.dead_letter_threshold and cooled:
            self.last_dead_alert = now
            messages.append(f"⚠️ 최근 10분 발송 실패 {dead}건 (dead_letter 확인)")
        failures = getattr(self.listener, "failures", 0)
        if failures >= 3 and "listener_errors" not in self.alerted:
            self.alerted.add("listener_errors")
            messages.append(f"⚠️ Telethon 재연결 {failures}회 연속 실패")
        elif failures == 0:
            self.alerted.discard("listener_errors")
        for message in messages:
            await self.alert_admin(message)
        return messages

    async def run(self, every_seconds: float = 60.0) -> None:
        while True:
            try:
                await self.check()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning("health check failed: %s", type(exc).__name__)
            await asyncio.sleep(every_seconds)
