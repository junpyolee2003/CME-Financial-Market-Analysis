"""One post in, zero or one alert out: seen-check → dedupe → render → queue → persist.

Persistence runs after the alert is queued so SQLite never sits on the hot path.
"""
from __future__ import annotations

import logging
import time
from collections import OrderedDict
from datetime import datetime, timedelta, timezone

from src.config import Settings
from src.dedupe import Deduper
from src.formatter import render, render_catch_up_summary
from src.models import Outgoing, RawPost, Story

log = logging.getLogger(__name__)


class Pipeline:
    def __init__(self, settings: Settings, storage, deduper: Deduper, notifier, targets: list[int],
                 clock=lambda: datetime.now(timezone.utc)):
        self.settings = settings
        self.storage = storage
        self.deduper = deduper
        self.notifier = notifier
        self.targets = targets
        self.clock = clock
        self.recent_ids: OrderedDict[tuple[str, int], None] = OrderedDict()
        self.stats = {"posts": 0, "stories": 0, "duplicates": 0, "skipped_seen": 0}

    def render_story(self, story: Story) -> str:
        return render(story, latency_s=story.latency_s, tz=self.settings.format.timezone,
                      body_max=self.settings.format.body_max_chars)

    def _remember(self, key: tuple[str, int]) -> bool:
        """False if this exact channel message was already handled (Telethon/fallback/catch-up overlap)."""
        if key in self.recent_ids:
            return False
        self.recent_ids[key] = None
        if len(self.recent_ids) > 5000:
            self.recent_ids.popitem(last=False)
        return True

    def _latency(self, post: RawPost) -> float:
        now = self.clock()
        if post.via == "replay":  # historical timestamps: show processing time only
            return (now - post.received_at).total_seconds()
        return (now - post.posted_at).total_seconds()

    async def handle(self, post: RawPost) -> Story | None:
        started = time.perf_counter()
        if not self._remember((post.channel, post.msg_id)):
            self.stats["skipped_seen"] += 1
            return None
        self.stats["posts"] += 1
        story, is_new = self.deduper.process(post)
        if is_new:
            self.stats["stories"] += 1
            story.latency_s = self._latency(post)
            html = self.render_story(story)
            receive_ms = 0 if post.via == "replay" else int((post.received_at - post.posted_at).total_seconds() * 1000)
            timings = {"receive": receive_ms,
                       "process": int((time.perf_counter() - started) * 1000)}
            for chat_id in self.targets:
                await self.notifier.submit(chat_id, Outgoing(story, html, post.photo_fetch, False, timings))
        else:
            self.stats["duplicates"] += 1
        post_id = await self.storage.save_post(post, story, is_new)
        if is_new:
            story.post_id = post_id
        await self.storage.mark_seen(post)
        if not is_new and story.changed:
            await self.notifier.update_sources(story)
        return story

    async def handle_catch_up(self, posts: list[RawPost]) -> None:
        """Posts missed while offline: recent ones individually, older ones as one summary."""
        cutoff = self.clock() - timedelta(minutes=self.settings.catch_up.individual_minutes)
        old = [p for p in posts if p.posted_at < cutoff]
        recent = [p for p in posts if p.posted_at >= cutoff]
        summary_stories = []
        for post in sorted(old, key=lambda p: p.posted_at):
            if not self._remember((post.channel, post.msg_id)):
                continue
            story, is_new = self.deduper.process(post)
            await self.storage.save_post(post, story, is_new)
            await self.storage.mark_seen(post)
            if is_new:
                summary_stories.append(story)
        if summary_stories:
            html = render_catch_up_summary(summary_stories, tz=self.settings.format.timezone)
            for chat_id in self.targets:
                await self.notifier.submit(chat_id, Outgoing(summary_stories[0], html, None, False, {}))
            log.info("catch-up summary: %d stories older than %d min", len(summary_stories),
                     self.settings.catch_up.individual_minutes)
        for post in sorted(recent, key=lambda p: p.posted_at):
            await self.handle(post)
