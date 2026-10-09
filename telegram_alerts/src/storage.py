"""SQLite persistence. All SQL lives here."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import aiosqlite

from src.models import RawPost, Story

SCHEMA = """
CREATE TABLE IF NOT EXISTS channels(
    username TEXT PRIMARY KEY, last_message_id INTEGER, last_seen_at TEXT, via TEXT);
CREATE TABLE IF NOT EXISTS posts(
    id INTEGER PRIMARY KEY, channel TEXT, msg_id INTEGER, posted_at TEXT, received_at TEXT,
    text TEXT, norm TEXT, numbers TEXT, tags TEXT, priority TEXT, story_id INTEGER, via TEXT,
    UNIQUE(channel, msg_id));
CREATE TABLE IF NOT EXISTS stories(
    id INTEGER PRIMARY KEY, first_post_id INTEGER, first_at TEXT, sources TEXT);
CREATE TABLE IF NOT EXISTS sent_messages(
    story_id INTEGER, chat_id INTEGER, message_id INTEGER, kind TEXT, sent_at TEXT,
    PRIMARY KEY(story_id, chat_id));
CREATE TABLE IF NOT EXISTS subscribers(
    chat_id INTEGER PRIMARY KEY, kind TEXT CHECK(kind IN ('group','dm')), mode TEXT DEFAULT 'relevant',
    tags TEXT DEFAULT '["CL","NG","NQ","GC","SI"]', muted_until TEXT, active INTEGER DEFAULT 1, created_at TEXT);
CREATE TABLE IF NOT EXISTS keyword_overrides(
    product TEXT, keyword TEXT, action TEXT CHECK(action IN ('add','rm')), by_chat INTEGER, at TEXT);
CREATE TABLE IF NOT EXISTS delivery_log(
    post_id INTEGER, story_id INTEGER, chat_id INTEGER, t_receive_ms INTEGER, t_process_ms INTEGER,
    t_send_ms INTEGER, total_latency_ms INTEGER, status TEXT, error TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS dead_letter(
    id INTEGER PRIMARY KEY, chat_id INTEGER, payload TEXT, error TEXT, at TEXT);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Storage:
    def __init__(self, path: Path | str):
        self.path = str(path)
        self.db: aiosqlite.Connection | None = None

    async def open(self) -> "Storage":
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.db = await aiosqlite.connect(self.path)
        await self.db.executescript(SCHEMA)
        await self.db.execute("PRAGMA journal_mode=WAL")
        await self.db.commit()
        return self

    async def close(self) -> None:
        if self.db:
            await self.db.close()

    # channels -----------------------------------------------------------
    async def last_message_id(self, channel: str) -> int | None:
        async with self.db.execute("SELECT last_message_id FROM channels WHERE username=?", (channel,)) as cur:
            row = await cur.fetchone()
        return row[0] if row else None

    async def mark_seen(self, post: RawPost) -> None:
        await self.db.execute(
            """INSERT INTO channels(username, last_message_id, last_seen_at, via) VALUES(?,?,?,?)
               ON CONFLICT(username) DO UPDATE SET
                 last_message_id=MAX(COALESCE(last_message_id, 0), excluded.last_message_id),
                 last_seen_at=excluded.last_seen_at, via=excluded.via""",
            (post.channel, post.msg_id, post.received_at.isoformat(), post.via))
        await self.db.commit()

    async def set_baseline(self, channel: str, msg_id: int) -> None:
        await self.db.execute(
            "INSERT OR IGNORE INTO channels(username, last_message_id, last_seen_at, via) VALUES(?,?,?,?)",
            (channel, msg_id, now_iso(), "baseline"))
        await self.db.commit()

    # posts and stories --------------------------------------------------
    async def next_story_id(self) -> int:
        async with self.db.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM stories") as cur:
            return (await cur.fetchone())[0]

    async def save_post(self, post: RawPost, story: Story, is_new: bool, tags=(), priority: str = "") -> int:
        if is_new:
            await self.db.execute("INSERT OR REPLACE INTO stories(id, first_post_id, first_at, sources) VALUES(?,?,?,?)",
                                  (story.id, None, story.first.posted_at.isoformat(), json.dumps(story.sources)))
        else:
            await self.db.execute("UPDATE stories SET sources=? WHERE id=?", (json.dumps(story.sources), story.id))
        cur = await self.db.execute(
            """INSERT OR IGNORE INTO posts(channel, msg_id, posted_at, received_at, text, norm, numbers, tags,
                                           priority, story_id, via) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (post.channel, post.msg_id, post.posted_at.isoformat(), post.received_at.isoformat(), post.text,
             story.norm, json.dumps(sorted(story.numbers)), json.dumps(list(tags)), priority, story.id, post.via))
        post_id = cur.lastrowid
        if is_new:
            await self.db.execute("UPDATE stories SET first_post_id=? WHERE id=?", (post_id, story.id))
        await self.db.commit()
        return post_id

    async def already_seen(self, channel: str, msg_id: int) -> bool:
        async with self.db.execute("SELECT 1 FROM posts WHERE channel=? AND msg_id=?", (channel, msg_id)) as cur:
            return await cur.fetchone() is not None

    # sending ------------------------------------------------------------
    async def record_sent(self, story_id: int, chat_id: int, message_id: int, kind: str) -> None:
        await self.db.execute("INSERT OR REPLACE INTO sent_messages VALUES(?,?,?,?,?)",
                              (story_id, chat_id, message_id, kind, now_iso()))
        await self.db.commit()

    async def sent_for_story(self, story_id: int) -> list[tuple[int, int, str]]:
        async with self.db.execute("SELECT chat_id, message_id, kind FROM sent_messages WHERE story_id=?",
                                   (story_id,)) as cur:
            return list(await cur.fetchall())

    async def log_delivery(self, *, post_id, story_id, chat_id, timings: dict, status: str, error: str = "") -> None:
        await self.db.execute(
            "INSERT INTO delivery_log VALUES(?,?,?,?,?,?,?,?,?,?)",
            (post_id, story_id, chat_id, timings.get("receive"), timings.get("process"), timings.get("send"),
             timings.get("total"), status, error, now_iso()))
        await self.db.commit()

    async def dead_letter(self, chat_id: int, payload: str, error: str) -> None:
        await self.db.execute("INSERT INTO dead_letter(chat_id, payload, error, at) VALUES(?,?,?,?)",
                              (chat_id, payload, error, now_iso()))
        await self.db.commit()

    # subscribers ----------------------------------------------------------
    async def upsert_subscriber(self, chat_id: int, kind: str, mode: str = "relevant") -> None:
        await self.db.execute(
            """INSERT INTO subscribers(chat_id, kind, mode, created_at, active) VALUES(?,?,?,?,1)
               ON CONFLICT(chat_id) DO UPDATE SET active=1""", (chat_id, kind, mode, now_iso()))
        await self.db.commit()

    async def deactivate_subscriber(self, chat_id: int) -> None:
        await self.db.execute("UPDATE subscribers SET active=0 WHERE chat_id=?", (chat_id,))
        await self.db.commit()

    async def update_subscriber(self, chat_id: int, **fields) -> None:
        allowed = {"mode", "tags", "muted_until"}
        if not fields or set(fields) - allowed:
            raise ValueError(f"unknown subscriber fields: {set(fields) - allowed}")
        values = [json.dumps(v) if k == "tags" else v for k, v in fields.items()]
        sets = ", ".join(f"{k}=?" for k in fields)
        await self.db.execute(f"UPDATE subscribers SET {sets} WHERE chat_id=?", (*values, chat_id))
        await self.db.commit()

    async def active_subscribers(self):
        from src.subscribers import Subscriber
        async with self.db.execute(
                "SELECT chat_id, kind, mode, tags, muted_until FROM subscribers WHERE active=1") as cur:
            return [Subscriber.from_row(row) for row in await cur.fetchall()]

    # keyword overrides ----------------------------------------------------
    async def add_override(self, product: str, keyword: str, action: str, by_chat: int) -> None:
        await self.db.execute("INSERT INTO keyword_overrides VALUES(?,?,?,?,?)",
                              (product, keyword, action, by_chat, now_iso()))
        await self.db.commit()

    async def overrides(self) -> list[tuple[str, str, str]]:
        async with self.db.execute("SELECT product, keyword, action FROM keyword_overrides ORDER BY rowid") as cur:
            return [tuple(r) for r in await cur.fetchall()]

    # status ---------------------------------------------------------------
    async def channel_status(self, since_iso: str) -> list[tuple]:
        """(channel, last_seen_at, via, posts_since, avg_receive_ms, avg_total_ms) per channel."""
        async with self.db.execute(
            """SELECT c.username, c.last_seen_at, c.via,
                      (SELECT COUNT(*) FROM posts p WHERE p.channel=c.username AND p.received_at>=?),
                      (SELECT AVG((julianday(p.received_at)-julianday(p.posted_at))*86400000) FROM posts p
                         WHERE p.channel=c.username AND p.received_at>=? AND p.via IN ('telethon','fallback')),
                      (SELECT AVG(d.total_latency_ms) FROM delivery_log d JOIN posts p ON p.id=d.post_id
                         WHERE p.channel=c.username AND d.at>=? AND d.status='sent')
               FROM channels c ORDER BY c.username""", (since_iso, since_iso, since_iso)) as cur:
            return list(await cur.fetchall())
