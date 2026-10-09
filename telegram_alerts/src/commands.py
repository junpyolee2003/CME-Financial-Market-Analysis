"""Bot commands. `Commands` holds the logic (testable without Telegram); `build_router` wires aiogram."""
from __future__ import annotations

import html
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from src.classifier import MACRO, PRODUCTS, Classification, URGENT
from src.formatter import render
from src.models import Outgoing, RawPost, Story
from src.subscribers import MODES

log = logging.getLogger(__name__)

HELP = """<b>명령어</b>
/start — 알림 구독 시작
/stop — 구독 중지
/mode all|relevant|urgent_only — 받을 등급
/tags CL NG NQ GC SI — 받을 상품 (여러 개)
/mute &lt;분&gt; — 잠시 끄기 (0이면 해제)
/status — 채널별 마지막 수신·평균 지연
/test — 테스트 알림
/kw add|rm &lt;상품&gt; &lt;키워드&gt; — 키워드 편집 (관리자)"""


@dataclass
class Context:
    chat_id: int
    user_id: int
    chat_type: str          # private | group | supergroup
    args: str = ""


class Commands:
    def __init__(self, *, storage, registry, classifier, notifier, admin_id: int | None, team_chat_id: int | None,
                 tz: str = "Asia/Seoul", alert_admin=None):
        self.storage = storage
        self.registry = registry
        self.classifier = classifier
        self.notifier = notifier
        self.admin_id = admin_id
        self.team_chat_id = team_chat_id
        self.tz = ZoneInfo(tz)
        self.alert_admin = alert_admin

    def _is_admin(self, ctx: Context) -> bool:
        return self.admin_id is not None and ctx.user_id == self.admin_id

    def _may_configure(self, ctx: Context) -> bool:
        """Anyone configures their own DM; group settings belong to the admin."""
        return ctx.chat_type == "private" or self._is_admin(ctx)

    async def _known(self, ctx: Context) -> bool:
        return ctx.chat_id in self.registry.by_chat

    async def start(self, ctx: Context) -> str:
        if ctx.chat_type != "private" and ctx.chat_id != self.team_chat_id and not self._is_admin(ctx):
            return "이 그룹은 팀 그룹으로 등록되어 있지 않습니다. 관리자가 /start 해야 합니다."
        kind = "dm" if ctx.chat_type == "private" else "group"
        await self.storage.upsert_subscriber(ctx.chat_id, kind)
        await self.registry.load()
        if kind == "dm" and self.alert_admin and not self._is_admin(ctx):
            await self.alert_admin(f"👤 새 DM 구독자: {ctx.user_id}")
        sub = self.registry.by_chat[ctx.chat_id]
        return (f"구독을 시작했습니다. 모드 <b>{sub.mode}</b>, 상품 {' '.join(sub.tags)}\n\n" + HELP)

    async def stop(self, ctx: Context) -> str:
        if not self._may_configure(ctx):
            return "그룹 설정은 관리자만 바꿀 수 있습니다."
        await self.storage.deactivate_subscriber(ctx.chat_id)
        await self.registry.load()
        return "구독을 중지했습니다. 다시 받으려면 /start"

    async def mode(self, ctx: Context) -> str:
        if not self._may_configure(ctx):
            return "그룹 설정은 관리자만 바꿀 수 있습니다."
        if not await self._known(ctx):
            return "먼저 /start 하세요."
        value = ctx.args.strip().lower()
        if value not in MODES:
            return "사용법: /mode all|relevant|urgent_only"
        await self.storage.update_subscriber(ctx.chat_id, mode=value)
        await self.registry.load()
        return f"모드를 <b>{value}</b>(으)로 바꿨습니다."

    async def tags(self, ctx: Context) -> str:
        if not self._may_configure(ctx):
            return "그룹 설정은 관리자만 바꿀 수 있습니다."
        if not await self._known(ctx):
            return "먼저 /start 하세요."
        chosen = [t.upper() for t in ctx.args.replace(",", " ").split()]
        invalid = [t for t in chosen if t not in PRODUCTS]
        if not chosen or invalid:
            return f"사용법: /tags {' '.join(PRODUCTS)} (잘못된 값: {' '.join(invalid) or '없음'})"
        chosen = [t for t in PRODUCTS if t in chosen]
        await self.storage.update_subscriber(ctx.chat_id, tags=chosen)
        await self.registry.load()
        return f"받을 상품: {' '.join(chosen)} (MACRO·태그 없는 긴급 알림은 항상 포함)"

    async def mute(self, ctx: Context) -> str:
        if not self._may_configure(ctx):
            return "그룹 설정은 관리자만 바꿀 수 있습니다."
        if not await self._known(ctx):
            return "먼저 /start 하세요."
        try:
            minutes = int(ctx.args.strip())
            if not 0 <= minutes <= 24 * 60:
                raise ValueError
        except ValueError:
            return "사용법: /mute <분> (0~1440, 0이면 해제)"
        until = None if minutes == 0 else (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat()
        await self.storage.update_subscriber(ctx.chat_id, muted_until=until)
        await self.registry.load()
        if until is None:
            return "음소거를 해제했습니다."
        local = datetime.fromisoformat(until).astimezone(self.tz).strftime("%H:%M")
        return f"{minutes}분 동안 알림을 끕니다 ({local} KST까지)."

    async def status(self, ctx: Context) -> str:
        since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
        rows = await self.storage.channel_status(since)
        if not rows:
            return "아직 수신 기록이 없습니다."
        now = datetime.now(timezone.utc)
        lines = ["<b>채널 상태 (최근 24시간)</b>"]
        for channel, last_seen, via, count, receive_ms, total_ms in rows:
            if last_seen:
                seen = datetime.fromisoformat(last_seen)
                ago = int((now - seen).total_seconds())
                seen_text = f"{seen.astimezone(self.tz):%m-%d %H:%M:%S} KST ({ago // 60}분 전)"
            else:
                seen_text = "없음"
            receive = f"{receive_ms / 1000:.1f}s" if receive_ms is not None else "—"
            total = f"{total_ms / 1000:.1f}s" if total_ms is not None else "—"
            lines.append(f"@{html.escape(channel)} · {seen_text} · {count}건 · 수신 {receive} · 발송 완료 {total} · {via}")
        return "\n".join(lines)

    async def test(self, ctx: Context) -> str | None:
        now = datetime.now(timezone.utc)
        post = RawPost("financialjuice", 0, now, now, "TEST: WTI crude futures surge 3% after EIA draw\n알림 경로 점검용 메시지입니다.")
        story = Story(0, post, "", frozenset(), False, [("financialjuice", 0.0)], latency_s=0.0)
        c = Classification(["CL"], URGENT)
        await self.notifier.submit(ctx.chat_id, Outgoing(story, render(story, latency_s=0.0, header=c.header() + " (테스트)"),
                                                         None, True, {}))
        return None  # the alert itself is the reply

    async def kw(self, ctx: Context) -> str:
        if not self._is_admin(ctx):
            return "관리자만 쓸 수 있습니다."
        parts = ctx.args.split(maxsplit=2)
        if len(parts) < 3 or parts[0] not in {"add", "rm"} or parts[1].upper() not in (*PRODUCTS, MACRO):
            return f"사용법: /kw add|rm &lt;{'|'.join((*PRODUCTS, MACRO))}&gt; &lt;키워드&gt;"
        action, product, keyword = parts[0], parts[1].upper(), parts[2].strip().strip('"')
        self.classifier.apply_override(product, keyword, action)
        await self.storage.add_override(product, keyword, action, ctx.user_id)
        return f"{product} 키워드 {'추가' if action == 'add' else '삭제'}: {html.escape(keyword)}"

    async def help(self, ctx: Context) -> str:
        return HELP


def build_router(commands: Commands):
    from aiogram import Router
    from aiogram.filters import Command, CommandObject
    from aiogram.types import Message

    router = Router()

    def bind(name: str):
        @router.message(Command(name))
        async def handler(message: Message, command: CommandObject):
            ctx = Context(message.chat.id, message.from_user.id if message.from_user else 0,
                          message.chat.type, command.args or "")
            try:
                reply = await getattr(commands, name)(ctx)
            except Exception as exc:
                log.exception("command /%s failed", name)
                reply = f"처리 중 오류: {type(exc).__name__}"
            if reply:
                await message.answer(reply)
        return handler

    for name in ("start", "stop", "mode", "tags", "mute", "status", "test", "kw", "help"):
        bind(name)
    return router
