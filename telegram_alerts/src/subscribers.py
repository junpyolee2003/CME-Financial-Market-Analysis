"""Who receives which alert: mode (all | relevant | urgent_only), product tags, mute."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone

from src.classifier import OTHER, PRODUCTS, URGENT, Classification

MODES = ("all", "relevant", "urgent_only")


@dataclass
class Subscriber:
    chat_id: int
    kind: str                                   # group | dm
    mode: str = "relevant"
    tags: list[str] = field(default_factory=lambda: list(PRODUCTS))
    muted_until: datetime | None = None

    @classmethod
    def from_row(cls, row) -> "Subscriber":
        chat_id, kind, mode, tags, muted = row
        return cls(chat_id, kind, mode, json.loads(tags) if tags else list(PRODUCTS),
                   datetime.fromisoformat(muted) if muted else None)

    def wants(self, c: Classification, now: datetime | None = None) -> bool:
        now = now or datetime.now(timezone.utc)
        if self.muted_until and now < self.muted_until:
            return False
        if self.mode == "urgent_only" and c.priority != URGENT:
            return False
        if self.mode == "relevant" and c.priority == OTHER:
            return False
        # Product filter: an alert tagged only with products this chat did not choose is dropped.
        # MACRO-only or untagged alerts (e.g. a generic BREAKING print) affect every product and pass.
        if c.products and not set(c.products) & set(self.tags):
            return False
        return True


class Registry:
    """In-memory copy of active subscribers so routing never waits on SQLite."""

    def __init__(self, storage, muted_products=()):
        self.storage = storage
        self.by_chat: dict[int, Subscriber] = {}
        self.muted_products = set(muted_products)   # settings.yaml: products the team does not trade

    async def load(self) -> None:
        self.by_chat = {s.chat_id: s for s in await self.storage.active_subscribers()}

    def recipients(self, c: Classification, now: datetime | None = None) -> list[int]:
        # Tagged with nothing but muted products: nobody gets it. One other tag (e.g. MACRO) is enough to send.
        if c.tags and set(c.tags) <= self.muted_products:
            return []
        return [s.chat_id for s in self.by_chat.values() if s.wants(c, now)]

    def unmuted(self, now: datetime | None = None) -> list[int]:
        now = now or datetime.now(timezone.utc)
        return [s.chat_id for s in self.by_chat.values() if not (s.muted_until and now < s.muted_until)]
