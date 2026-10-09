"""Event calendar from config/events.yaml (times in US Eastern, DST-aware)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from src.classifier import MACRO
from src.config import ROOT

ET = ZoneInfo("America/New_York")
WEEKDAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}


@dataclass(frozen=True)
class Event:
    name: str
    at: datetime          # aware, UTC
    tags: tuple[str, ...]


def _et(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%d %H:%M").replace(tzinfo=ET).astimezone(timezone.utc)


class Calendar:
    def __init__(self, config: dict):
        self.window = timedelta(minutes=config.get("window_minutes", 5))
        self.pre_alert = timedelta(minutes=config.get("pre_alert_minutes", 10))
        self.pre_alert_enabled = bool(config.get("pre_alert", True))
        self.weekly = config.get("weekly") or []
        self.exceptions = {(e["name"], str(e["date"])): e for e in config.get("weekly_exceptions") or []}
        self.dated = [Event(d["name"], _et(str(d["at"])), tuple(d.get("tags") or [MACRO]))
                      for d in config.get("dated") or []]

    @classmethod
    def from_file(cls, path: Path | None = None) -> "Calendar":
        return cls(yaml.safe_load((path or ROOT / "config/events.yaml").read_text(encoding="utf-8")) or {})

    def events_between(self, start: datetime, end: datetime) -> list[Event]:
        """All events whose time falls in [start, end] (UTC-aware)."""
        found = [e for e in self.dated if start <= e.at <= end]
        day = start.astimezone(ET).date() - timedelta(days=1)
        last = end.astimezone(ET).date() + timedelta(days=1)
        while day <= last:
            for spec in self.weekly:
                if day.weekday() != WEEKDAYS[spec["weekday"]]:
                    continue
                exception = self.exceptions.get((spec["name"], day.isoformat()))
                if exception and exception.get("skip"):
                    continue
                if exception and exception.get("moved_to"):
                    at = _et(str(exception["moved_to"]))
                else:
                    hh, mm = map(int, str(spec["time"]).split(":"))
                    at = datetime.combine(day, time(hh, mm), ET).astimezone(timezone.utc)
                if start <= at <= end:
                    found.append(Event(spec["name"], at, tuple(spec.get("tags") or [MACRO])))
            day += timedelta(days=1)
        return sorted(found, key=lambda e: e.at)

    def active_tags(self, now: datetime) -> set[str]:
        """Tags of events within ±window of now."""
        return {t for e in self.events_between(now - self.window, now + self.window) for t in e.tags}

    def upcoming_pre_alerts(self, now: datetime, horizon: timedelta) -> list[Event]:
        """Events whose pre-alert moment falls in [now, now + horizon)."""
        if not self.pre_alert_enabled:
            return []
        return [e for e in self.events_between(now + self.pre_alert, now + self.pre_alert + horizon)
                if now <= e.at - self.pre_alert < now + horizon]
