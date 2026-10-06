"""Backup collection from the public web preview https://t.me/s/<username>.

Used for channels the Telethon listener cannot serve right now (session down or expired,
or the account has not joined the channel). Read-only HTTP GETs every `poll_seconds`.
"""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timedelta, timezone

import httpx
from selectolax.parser import HTMLParser

from src.models import RawPost

log = logging.getLogger(__name__)
PHOTO_URL = re.compile(r"background-image:url\('([^']+)'\)")


def parse_preview(channel: str, html: str) -> list[dict]:
    """Messages on a t.me/s page as dicts: id, posted_at, text, photo_url."""
    tree = HTMLParser(html)
    out = []
    for node in tree.css("div.tgme_widget_message[data-post]"):
        post = node.attributes.get("data-post") or ""
        try:
            msg_id = int(post.rsplit("/", 1)[1])
        except (IndexError, ValueError):
            continue
        time_node = node.css_first("time[datetime]")
        if not time_node:
            continue
        text_node = node.css_first(".tgme_widget_message_text")
        text = ""
        if text_node:
            for br in text_node.css("br"):
                br.replace_with("\n")
            text = text_node.text(separator="", strip=False).strip()
        photo = node.css_first(".tgme_widget_message_photo_wrap")
        match = PHOTO_URL.search(photo.attributes.get("style") or "") if photo else None
        out.append({"id": msg_id, "posted_at": datetime.fromisoformat(time_node.attributes["datetime"]),
                    "text": text, "photo_url": match.group(1) if match else None})
    return sorted(out, key=lambda m: m["id"])


class FallbackScraper:
    def __init__(self, *, storage, on_post, on_catch_up=None, catch_up_minutes: float = 30.0,
                 poll_seconds: float = 15.0, client: httpx.AsyncClient | None = None):
        self.storage = storage
        self.on_post = on_post
        # A batch that contains posts older than catch_up_minutes (e.g. after downtime) goes to
        # on_catch_up, which sends recent posts individually and summarises the older ones.
        self.on_catch_up = on_catch_up
        self.catch_up_minutes = catch_up_minutes
        self.poll_seconds = poll_seconds
        self.client = client or httpx.AsyncClient(timeout=10.0, headers={"User-Agent": "Mozilla/5.0"},
                                                  follow_redirects=True)
        self.channels: set[str] = set()      # channels currently served by the fallback
        self.errors: dict[str, int] = {}

    def set_channels(self, channels: set[str]) -> None:
        if channels != self.channels:
            log.info("fallback channels: %s", sorted(channels) or "none")
        self.channels = set(channels)

    def _photo_fetch(self, url: str):
        async def fetch():
            response = await self.client.get(url)
            response.raise_for_status()
            return response.content
        return fetch

    async def poll_channel(self, channel: str) -> int:
        response = await self.client.get(f"https://t.me/s/{channel}")
        response.raise_for_status()
        messages = parse_preview(channel, response.text)
        if not messages:
            return 0
        last = await self.storage.last_message_id(channel)
        if last is None:  # first sight: start from now, do not replay history
            await self.storage.set_baseline(channel, messages[-1]["id"])
            return 0
        now = datetime.now(timezone.utc)
        posts = [RawPost(channel=channel, msg_id=m["id"], posted_at=m["posted_at"].astimezone(timezone.utc),
                         received_at=now, text=m["text"],
                         photo_fetch=self._photo_fetch(m["photo_url"]) if m["photo_url"] else None, via="fallback")
                 for m in messages if m["id"] > last]
        cutoff = now - timedelta(minutes=self.catch_up_minutes)
        if self.on_catch_up and any(p.posted_at < cutoff for p in posts):
            await self.on_catch_up(posts)
        else:
            for post in posts:
                await self.on_post(post)
        return len(posts)

    async def run(self) -> None:
        while True:
            for channel in sorted(self.channels):
                try:
                    await self.poll_channel(channel)
                    self.errors[channel] = 0
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    self.errors[channel] = self.errors.get(channel, 0) + 1
                    log.warning("fallback %s failed (%d in a row): %s", channel, self.errors[channel],
                                type(exc).__name__)
            await asyncio.sleep(self.poll_seconds)

    async def close(self) -> None:
        await self.client.aclose()
