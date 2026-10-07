"""Read source channels with a Telethon user session. Read-only: no joins, posts or reactions.

Telegram pushes NewMessage updates only for channels the account has joined, so the
operator joins the source channels once in the Telegram app (README, 최초 설정).
Channels the account has not joined are left to the web-preview fallback (src.supervisor).
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from telethon import TelegramClient, events, utils
from telethon.errors import AuthKeyUnregisteredError, SessionRevokedError, UserDeactivatedError
from telethon.sessions import StringSession

from src.models import RawPost

log = logging.getLogger(__name__)
SESSION_ERRORS = (AuthKeyUnregisteredError, SessionRevokedError, UserDeactivatedError)


class SessionExpired(Exception):
    pass


def to_post(channel: str, message, client, via: str) -> RawPost:
    photo_fetch = None
    if getattr(message, "photo", None):
        async def photo_fetch(message=message):
            return await client.download_media(message, file=bytes)
    return RawPost(channel=channel, msg_id=message.id, posted_at=message.date.astimezone(timezone.utc),
                   received_at=datetime.now(timezone.utc), text=message.message or "",
                   photo_fetch=photo_fetch, via=via)


class Listener:
    def __init__(self, *, api_id: int, api_hash: str, session: str, channels: list[str], storage,
                 on_post, on_catch_up, alert_admin, max_catch_up: int = 500):
        self.api_id, self.api_hash, self.session = api_id, api_hash, session
        self.channels = channels
        self.storage = storage
        self.on_post = on_post
        self.on_catch_up = on_catch_up
        self.alert_admin = alert_admin
        self.max_catch_up = max_catch_up
        self.connected = asyncio.Event()
        self.not_joined: set[str] = set()   # served by the web-preview fallback instead
        self.session_expired = False
        self.failures = 0                   # consecutive failed connection attempts
        self.session_retry_seconds = 600

    async def run(self) -> None:
        backoff = 1
        while True:
            client = TelegramClient(StringSession(self.session), self.api_id, self.api_hash,
                                    auto_reconnect=True, sequential_updates=False)
            try:
                await client.connect()
                if not await client.is_user_authorized():
                    raise SessionExpired("session not authorized")
                entities = await self._resolve(client)
                await self._catch_up(client, entities)
                by_id = {utils.get_peer_id(entity): name for name, entity in entities.items()}

                @client.on(events.NewMessage(chats=list(entities.values())))
                async def handler(event):
                    name = by_id.get(event.chat_id)
                    await self.on_post(to_post(name or str(event.chat_id), event.message, client, "telethon"))

                self.connected.set()
                self.session_expired = False
                self.failures = 0
                log.info("listening on %d channels", len(entities))
                backoff = 1
                await client.run_until_disconnected()
                log.warning("telethon disconnected")
            except (*SESSION_ERRORS, SessionExpired) as exc:
                if not self.session_expired:
                    await self.alert_admin(f"⚠️ Telethon 세션 만료/미인증({type(exc).__name__}). 보조 수집으로 계속합니다. "
                                           "python -m src.login 으로 세션을 다시 발급해 .env를 바꾼 뒤 재시작하세요.")
                self.session_expired = True
                self.connected.clear()
                await client.disconnect()
                await asyncio.sleep(self.session_retry_seconds)
                continue
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.failures += 1
                log.warning("listener error %s; reconnect in %ss", type(exc).__name__, backoff)
            finally:
                self.connected.clear()
                await client.disconnect()
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 300)

    async def _resolve(self, client) -> dict:
        entities, not_joined = {}, []
        for name in self.channels:
            try:
                entity = await client.get_entity(name)
            except Exception as exc:
                await self.alert_admin(f"⚠️ 채널 @{name} 조회 실패: {type(exc).__name__}")
                continue
            if getattr(entity, "left", False):
                not_joined.append(name)
            else:
                entities[name] = entity
        if not_joined and set(not_joined) != self.not_joined:
            await self.alert_admin("⚠️ 수집 계정이 가입하지 않은 채널은 웹 미리보기(15초 간격)로 대신 받습니다: "
                                   + ", ".join("@" + n for n in not_joined)
                                   + "\n실시간으로 받으려면 Telegram 앱에서 직접 가입하세요(코드는 가입하지 않음).")
        self.not_joined = set(not_joined)
        return entities

    async def _catch_up(self, client, entities: dict) -> None:
        missed = []
        for name, entity in entities.items():
            last = await self.storage.last_message_id(name)
            if last is None:
                latest = await client.get_messages(entity, limit=1)
                if latest:
                    await self.storage.set_baseline(name, latest[0].id)  # first run: start from now
                continue
            async for message in client.iter_messages(entity, min_id=last, reverse=True, limit=self.max_catch_up):
                missed.append(to_post(name, message, client, "catch_up"))
        if missed:
            log.info("catching up %d missed posts", len(missed))
            await self.on_catch_up(missed)


class OfflineListener:
    """Stand-in when no Telethon session is configured: the supervisor then serves
    every channel from the web-preview fallback."""
    configured = False

    def __init__(self):
        self.connected = asyncio.Event()
        self.not_joined: set[str] = set()
        self.session_expired = True
        self.failures = 0

    async def run(self) -> None:
        await asyncio.Event().wait()
