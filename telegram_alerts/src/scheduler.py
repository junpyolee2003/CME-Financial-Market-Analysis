"""Send the "10 minutes before" notice for calendar events."""
from __future__ import annotations

import asyncio
import html
import logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from src.classifier import LABELS, RELEVANT, Classification
from src.events import ET, Calendar
from src.models import Outgoing, RawPost, Story

log = logging.getLogger(__name__)


def pre_alert_text(event, minutes: int, tz: str = "Asia/Seoul") -> str:
    local = event.at.astimezone(ZoneInfo(tz)).strftime("%H:%M KST")
    et = event.at.astimezone(ET).strftime("%H:%M ET")
    tags = "".join(f"[{LABELS.get(t, t)}]" for t in event.tags)
    return f"⏰ {tags} {minutes}분 후 <b>{html.escape(event.name)}</b> · {local} ({et})"


class PreAlertScheduler:
    def __init__(self, *, calendar: Calendar, registry, notifier, tz: str = "Asia/Seoul",
                 tick_seconds: float = 30.0, clock=lambda: datetime.now(timezone.utc)):
        self.calendar = calendar
        self.registry = registry
        self.notifier = notifier
        self.tz = tz
        self.tick = timedelta(seconds=tick_seconds)
        self.clock = clock
        self.sent: set[tuple[str, datetime]] = set()

    async def step(self) -> int:
        now = self.clock()
        count = 0
        minutes = int(self.calendar.pre_alert.total_seconds() // 60)
        for event in self.calendar.upcoming_pre_alerts(now, self.tick):
            key = (event.name, event.at)
            if key in self.sent:
                continue
            self.sent.add(key)
            text = pre_alert_text(event, minutes, self.tz)
            post = RawPost("calendar", 0, now, now, event.name, via="calendar")
            story = Story(0, post, "", frozenset(), False, [("calendar", 0.0)])
            for chat_id in self.registry.recipients(Classification(list(event.tags), RELEVANT), now):
                await self.notifier.submit(chat_id, Outgoing(story, text, None, False, {}))
                count += 1
        return count

    async def run(self) -> None:
        while True:
            try:
                await self.step()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning("pre-alert step failed: %s", type(exc).__name__)
            await asyncio.sleep(self.tick.total_seconds())
