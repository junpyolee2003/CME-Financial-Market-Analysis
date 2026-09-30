"""One post in, zero or one alert out: seen-check → dedupe → classify → route → render → queue → persist.

Persistence runs after the alert is queued so SQLite never sits on the hot path.
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections import OrderedDict
from datetime import datetime, timedelta, timezone

from src.classifier import OTHER, Classifier
from src.config import Settings
from src.dedupe import Deduper
from src.formatter import render, render_catch_up_summary
from src.models import Outgoing, RawPost, Story

log = logging.getLogger(__name__)


class Pipeline:
    def __init__(self, settings: Settings, storage, deduper: Deduper, notifier, registry, classifier: Classifier,
                 clock=lambda: datetime.now(timezone.utc), calendar=None, translator=None):
        self.settings = settings
        self.storage = storage
        self.deduper = deduper
        self.notifier = notifier
        self.registry = registry
        self.classifier = classifier
        self.clock = clock
        self.calendar = calendar
        self.translator = translator
        self.last_seen: dict[str, datetime] = {}  # per channel, for src.health
        self.background: set[asyncio.Task] = set()
        self.recent_ids: OrderedDict[tuple[str, int], None] = OrderedDict()
        self.stats = {"posts": 0, "stories": 0, "duplicates": 0, "skipped_seen": 0,
                      "urgent": 0, "relevant": 0, "other": 0, "no_recipient": 0}

    def render_story(self, story: Story) -> str:
        header = story.classification.header() if story.classification else ""
        return render(story, latency_s=story.latency_s, tz=self.settings.format.timezone,
                      body_max=self.settings.format.body_max_chars, header=header)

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
        self.last_seen[post.channel] = post.received_at
        if not self._remember((post.channel, post.msg_id)):
            self.stats["skipped_seen"] += 1
            return None
        self.stats["posts"] += 1
        story, is_new = self.deduper.process(post)
        if is_new:
            self.stats["stories"] += 1
            options = self.settings.options(post.channel)
            event_tags = self.calendar.active_tags(post.posted_at) if self.calendar else frozenset()
            story.classification = self.classifier.classify(post.text, event_tags=event_tags,
                                                            breaking_is_urgent=options.breaking_is_urgent)
            priority = story.classification.priority
            self.stats[priority] += 1
            recipients = self.registry.recipients(story.classification, self.clock())
            if recipients:
                story.latency_s = self._latency(post)
                html = self.render_story(story)
                receive_ms = 0 if post.via == "replay" else int((post.received_at - post.posted_at).total_seconds() * 1000)
                timings = {"receive": receive_ms, "process": int((time.perf_counter() - started) * 1000)}
                urgent = priority == "urgent"
                for chat_id in recipients:
                    await self.notifier.submit(chat_id, Outgoing(story, html, post.photo_fetch, urgent, timings))
                if self.translator and post.text.strip():
                    task = asyncio.create_task(self._add_summary(story))
                    self.background.add(task)
                    task.add_done_callback(self.background.discard)
            else:
                self.stats["no_recipient"] += 1
                if priority == OTHER:
                    log.debug("other (logged only): %s", post.text[:80])
        else:
            self.stats["duplicates"] += 1
        c = story.classification
        post_id = await self.storage.save_post(post, story, is_new, c.tags if c else (), c.priority if c else "")
        if is_new:
            story.post_id = post_id
        await self.storage.mark_seen(post)
        if not is_new and story.changed:
            await self.notifier.update_sources(story)
        return story

    async def _add_summary(self, story: Story, attempts: int = 5) -> None:
        """Korean one-liner, appended by edit once the original alert has been sent."""
        summary = await self.translator.summarize(story.first.text)
        if not summary:
            return
        story.summary_ko = summary
        for _ in range(attempts):  # the original may still be queued or bundled
            if await self.storage.sent_for_story(story.id):
                await self.notifier.update_sources(story)
                return
            await asyncio.sleep(2)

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
            if is_new:
                options = self.settings.options(post.channel)
                story.classification = self.classifier.classify(post.text, breaking_is_urgent=options.breaking_is_urgent)
            c = story.classification
            await self.storage.save_post(post, story, is_new, c.tags if c else (), c.priority if c else "")
            await self.storage.mark_seen(post)
            if is_new and c and c.priority != OTHER:  # the summary lists only relevant/urgent stories
                summary_stories.append(story)
        if summary_stories:
            html = render_catch_up_summary(summary_stories, tz=self.settings.format.timezone)
            for chat_id in self.registry.unmuted(self.clock()):
                await self.notifier.submit(chat_id, Outgoing(summary_stories[0], html, None, False, {}))
            log.info("catch-up summary: %d stories older than %d min", len(summary_stories),
                     self.settings.catch_up.individual_minutes)
        for post in sorted(recent, key=lambda p: p.posted_at):
            await self.handle(post)
