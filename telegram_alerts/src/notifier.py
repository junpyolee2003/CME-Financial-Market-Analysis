"""Deliver alerts through the Bot API (or the console in dry-run) under rate limits."""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timezone

from src.formatter import render_bundle
from src.models import Outgoing, Story
from src.ratelimit import RateLimiter

log = logging.getLogger(__name__)


class RetryAfter(Exception):
    def __init__(self, seconds: float):
        super().__init__(f"retry after {seconds}s")
        self.seconds = seconds


class TransientError(Exception):
    """Network hiccup: retry with backoff."""


class PermanentError(Exception):
    """Bad request, blocked bot, deleted chat: do not retry."""


class ConsoleSender:
    """Dry-run: print instead of calling Telegram."""

    def __init__(self, stream=None):
        import sys
        self.stream = stream or sys.stdout
        self.next_id = 1
        self.sent: list[tuple[str, int, str]] = []

    def _emit(self, kind: str, chat_id: int, body: str) -> int:
        message_id = self.next_id
        if not kind.startswith("edit"):
            self.next_id += 1
        self.sent.append((kind, chat_id, body))
        label = kind if kind.startswith("edit") else f"{kind} #{message_id}"
        print(f"\n[{label} → {chat_id}]\n{body}", file=self.stream, flush=True)
        return message_id

    async def send_text(self, chat_id: int, html: str) -> int:
        return self._emit("send", chat_id, html)

    async def send_photo(self, chat_id: int, photo: bytes, caption: str, reply_to: int | None = None) -> int:
        return self._emit(f"photo {len(photo)}B reply_to={reply_to}", chat_id, caption)

    async def edit_text(self, chat_id: int, message_id: int, html: str) -> None:
        self._emit(f"edit #{message_id}", chat_id, html)


class BotSender:
    """aiogram 3 wrapper that maps Telegram errors onto RetryAfter / Transient / Permanent."""

    def __init__(self, token: str):
        from aiogram import Bot
        from aiogram.client.default import DefaultBotProperties
        from aiogram.enums import ParseMode
        self.bot = Bot(token, default=DefaultBotProperties(parse_mode=ParseMode.HTML,
                                                           link_preview_is_disabled=True))

    async def _wrap(self, coro):
        from aiogram.exceptions import (TelegramBadRequest, TelegramForbiddenError, TelegramNetworkError,
                                        TelegramRetryAfter, TelegramServerError)
        try:
            return await coro
        except TelegramRetryAfter as exc:
            raise RetryAfter(exc.retry_after) from None
        except (TelegramNetworkError, TelegramServerError) as exc:
            raise TransientError(type(exc).__name__) from None
        except (TelegramBadRequest, TelegramForbiddenError) as exc:
            if "message is not modified" in str(exc):
                return None
            raise PermanentError(str(exc)[:200]) from None

    async def send_text(self, chat_id: int, html: str) -> int:
        message = await self._wrap(self.bot.send_message(chat_id, html))
        return message.message_id

    async def send_photo(self, chat_id: int, photo: bytes, caption: str, reply_to: int | None = None) -> int:
        from aiogram.types import BufferedInputFile, ReplyParameters
        reply = ReplyParameters(message_id=reply_to, allow_sending_without_reply=True) if reply_to else None
        message = await self._wrap(self.bot.send_photo(chat_id, BufferedInputFile(photo, "chart.jpg"),
                                                       caption=caption or None, reply_parameters=reply))
        return message.message_id

    async def edit_text(self, chat_id: int, message_id: int, html: str) -> None:
        await self._wrap(self.bot.edit_message_text(html, chat_id=chat_id, message_id=message_id))

    async def close(self) -> None:
        await self.bot.session.close()


@dataclass
class _Job:
    chat_id: int
    outgoing: Outgoing


class Notifier:
    def __init__(self, sender, limiter: RateLimiter, storage, *, bundle_seconds: float = 5.0,
                 render_story=None, max_attempts: int = 4):
        self.sender = sender
        self.limiter = limiter
        self.storage = storage
        self.bundle_seconds = bundle_seconds
        self.render_story = render_story  # callable(story) -> html, used when an alert is edited
        self.max_attempts = max_attempts
        self.queue: asyncio.Queue[_Job] = asyncio.Queue()
        self.pending: dict[int, list[Outgoing]] = {}
        self._last_flush = time.monotonic()

    # public -------------------------------------------------------------
    async def submit(self, chat_id: int, outgoing: Outgoing) -> None:
        await self.queue.put(_Job(chat_id, outgoing))

    async def run(self) -> None:
        while True:
            try:
                job = await asyncio.wait_for(self.queue.get(), timeout=self.bundle_seconds)
            except asyncio.TimeoutError:
                job = None
            if job:
                await self._dispatch(job)
                self.queue.task_done()
            if time.monotonic() - self._last_flush >= self.bundle_seconds:
                await self.flush()

    async def drain(self) -> None:
        """Send everything now (used by replay and shutdown)."""
        while not self.queue.empty():
            job = self.queue.get_nowait()
            await self._dispatch(job)
            self.queue.task_done()
        await self.flush(force=True)

    async def update_sources(self, story: Story) -> None:
        """A duplicate arrived: add its channel to every alert already sent for this story."""
        if not self.render_story:
            return
        html = self.render_story(story)
        for chat_id, message_id, kind in await self.storage.sent_for_story(story.id):
            if kind != "text":
                continue  # bundled or photo alerts are not rewritten
            if not self.limiter.try_acquire(chat_id):
                log.info("edit skipped (rate limit) story=%s chat=%s", story.id, chat_id)
                continue
            try:
                await self._call(self.sender.edit_text, chat_id, message_id, html)
            except Exception as exc:  # an edit is cosmetic; never let it block new alerts
                log.warning("edit failed story=%s chat=%s: %s", story.id, chat_id, exc)

    async def flush(self, force: bool = False) -> None:
        self._last_flush = time.monotonic()
        for chat_id, items in list(self.pending.items()):
            if not items:
                continue
            if not force and not self.limiter.try_acquire(chat_id):
                continue
            self.pending[chat_id] = []
            for body in render_bundle([o.text for o in items]):
                message_id = await self._deliver(chat_id, body, items[0])
                if message_id is not None:
                    for o in items:
                        await self.storage.record_sent(o.story.id, chat_id, message_id, "bundle")

    # internals ----------------------------------------------------------
    async def _dispatch(self, job: _Job) -> None:
        chat_id, outgoing = job.chat_id, job.outgoing
        if self.limiter.try_acquire(chat_id):
            pass
        elif outgoing.urgent:
            self.limiter.force(chat_id)
        else:
            self.pending.setdefault(chat_id, []).append(outgoing)
            return
        message_id = await self._deliver(chat_id, outgoing.text, outgoing)
        if message_id is None:
            return
        await self.storage.record_sent(outgoing.story.id, chat_id, message_id, "text")
        if outgoing.photo_fetch:
            asyncio.create_task(self._send_photo_reply(chat_id, message_id, outgoing))

    async def _send_photo_reply(self, chat_id: int, reply_to: int, outgoing: Outgoing) -> None:
        try:
            photo = await outgoing.photo_fetch()
            if photo:
                await self._call(self.sender.send_photo, chat_id, photo, "", reply_to)
        except Exception as exc:
            log.warning("photo failed story=%s: %s", outgoing.story.id, exc)

    async def _deliver(self, chat_id: int, body: str, outgoing: Outgoing) -> int | None:
        started = time.perf_counter()
        try:
            message_id = await self._call(self.sender.send_text, chat_id, body)
            status, error = "sent", ""
        except Exception as exc:
            message_id, status, error = None, "dead", f"{type(exc).__name__}: {exc}"[:300]
            await self.storage.dead_letter(chat_id, body, error)
            log.error("dead-letter chat=%s story=%s: %s", chat_id, outgoing.story.id, error)
        timings = dict(outgoing.timings_ms)
        timings["send"] = int((time.perf_counter() - started) * 1000)
        first = outgoing.story.first
        origin = first.received_at if first.via == "replay" else first.posted_at  # replay timestamps are historical
        timings["total"] = int((datetime.now(timezone.utc) - origin).total_seconds() * 1000)
        await self.storage.log_delivery(post_id=outgoing.story.post_id, story_id=outgoing.story.id, chat_id=chat_id,
                                        timings=timings, status=status, error=error)
        log.info("delivery story=%s chat=%s %s receive=%sms process=%sms send=%sms total=%sms",
                 outgoing.story.id, chat_id, status, timings.get("receive"), timings.get("process"),
                 timings["send"], timings["total"])
        return message_id

    async def _call(self, fn, *args):
        for attempt in range(1, self.max_attempts + 1):
            try:
                return await fn(*args)
            except RetryAfter as exc:
                log.warning("429: waiting %.1fs", exc.seconds)
                await asyncio.sleep(exc.seconds)
            except TransientError as exc:
                if attempt == self.max_attempts:
                    raise
                await asyncio.sleep(min(2 ** attempt, 30))
                log.warning("transient error (%s), retry %d", exc, attempt)
        raise TransientError("retry budget exhausted")
