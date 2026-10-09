"""Plain data passed between pipeline stages."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Awaitable, Callable


@dataclass
class RawPost:
    channel: str
    msg_id: int
    posted_at: datetime          # channel timestamp (message.date, UTC, 1-second resolution)
    received_at: datetime        # when this process saw it (UTC)
    text: str
    photo_fetch: Callable[[], Awaitable[bytes | None]] | None = None  # downloaded after the text alert
    via: str = "telethon"        # telethon | fallback | replay | catch_up

    @property
    def link(self) -> str:
        return f"https://t.me/{self.channel}/{self.msg_id}"


@dataclass
class Story:
    """One piece of news, possibly seen on several channels."""
    id: int
    first: RawPost
    norm: str
    numbers: frozenset[str]
    is_actual: bool
    sources: list[tuple[str, float]] = field(default_factory=list)  # (channel, seconds after first)
    latency_s: float | None = None  # posted_at -> first send, shown again when the alert is edited
    post_id: int | None = None
    changed: bool = False           # last duplicate added a new source channel
    classification: Any = None      # src.classifier.Classification of the first post
    summary_ko: str | None = None   # optional one-line Korean summary, added by edit


@dataclass
class Outgoing:
    story: Story
    text: str
    photo_fetch: Callable[[], Awaitable[bytes | None]] | None = None
    urgent: bool = False
    timings_ms: dict[str, int] = field(default_factory=dict)
