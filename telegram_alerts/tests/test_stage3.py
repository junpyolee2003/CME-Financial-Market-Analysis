"""Fallback collection, supervisor switching, health checks, event calendar, pre-alerts, translation."""
import asyncio
import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from src.classifier import Classifier
from src.config import load_settings
from src.dedupe import Deduper
from src.events import Calendar
from src.fallback_scraper import FallbackScraper, parse_preview
from src.health import HealthMonitor, cme_open
from src.listener import OfflineListener
from src.models import RawPost
from src.notifier import ConsoleSender, Notifier
from src.pipeline import Pipeline
from src.ratelimit import RateLimiter
from src.scheduler import PreAlertScheduler
from src.storage import Storage
from src.subscribers import Registry
from src.supervisor import Supervisor
from src.translator import Translator

FIXTURE = Path(__file__).parent / "fixtures" / "preview_kobeissi.html"
UTC = timezone.utc


@pytest.fixture
async def storage():
    db = await Storage(":memory:").open()
    yield db
    await db.close()


# fallback ------------------------------------------------------------------
def test_parse_real_preview_page():
    messages = parse_preview("TheKobeissiLetter", FIXTURE.read_text(encoding="utf-8"))
    assert len(messages) == 20 and [m["id"] for m in messages] == sorted(m["id"] for m in messages)
    assert messages[-1]["id"] == 8078
    assert messages[-1]["posted_at"] == datetime(2026, 9, 30, 2, 42, 39, tzinfo=UTC)
    assert messages[-1]["text"].startswith("BREAKING: The US is officially closing its last major military base")
    assert sum(1 for m in messages if m["photo_url"]) == 17
    assert all(m["photo_url"].startswith("https://") for m in messages if m["photo_url"])


async def test_fallback_sets_baseline_then_emits_only_new_posts(storage):
    page = FIXTURE.read_text(encoding="utf-8")
    received = []

    async def on_post(post):
        received.append(post)

    def handler(request):
        return httpx.Response(200, text=page)
    scraper = FallbackScraper(storage=storage, on_post=on_post,
                              client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    assert await scraper.poll_channel("TheKobeissiLetter") == 0          # first sight: baseline only
    assert await storage.last_message_id("TheKobeissiLetter") == 8078
    await storage.db.execute("UPDATE channels SET last_message_id=8075")  # pretend we were 3 behind
    assert await scraper.poll_channel("TheKobeissiLetter") == 3
    assert [p.msg_id for p in received] == [8076, 8077, 8078]
    assert all(p.via == "fallback" for p in received)
    await scraper.close()


# supervisor ----------------------------------------------------------------
class FakeListener(OfflineListener):
    configured = True   # stands in for a real Telethon listener

    def __init__(self):
        super().__init__()
        self.session_expired = False


class FakeFallback:
    def __init__(self):
        self.channels = set()

    def set_channels(self, channels):
        self.channels = set(channels)


async def test_supervisor_switches_after_grace_and_back():
    now = [0.0]
    listener, fallback, notes = FakeListener(), FakeFallback(), []

    async def alert(text):
        notes.append(text)
    channels = ["a", "b", "c"]
    sup = Supervisor(listener=listener, fallback=fallback, channels=channels, alert_admin=alert,
                     grace_seconds=20, clock=lambda: now[0])
    listener.connected.set()
    listener.not_joined = {"c"}
    await sup.step()
    assert fallback.channels == {"c"} and notes == []           # only the unjoined channel
    listener.connected.clear()
    await sup.step()
    now[0] = 10
    await sup.step()
    assert fallback.channels == {"c"} and sup.mode == "telethon"  # still inside the grace period
    now[0] = 25
    await sup.step()
    assert fallback.channels == {"a", "b", "c"} and sup.mode == "fallback" and "전환" in notes[-1]
    listener.connected.set()
    await sup.step()
    assert fallback.channels == {"c"} and sup.mode == "telethon" and "복구" in notes[-1]


async def test_supervisor_uses_fallback_immediately_when_session_expired():
    listener, fallback, notes = FakeListener(), FakeFallback(), []

    async def alert(text):
        notes.append(text)
    listener.session_expired = True
    await Supervisor(listener=listener, fallback=fallback, channels=["a", "b"], alert_admin=alert).step()
    assert fallback.channels == {"a", "b"} and "세션 만료" in notes[0]


async def test_supervisor_says_not_configured_without_a_session():
    fallback, notes = FakeFallback(), []

    async def alert(text):
        notes.append(text)
    await Supervisor(listener=OfflineListener(), fallback=fallback, channels=["a"], alert_admin=alert).step()
    assert fallback.channels == {"a"} and "미설정" in notes[0] and "만료" not in notes[0]


# health --------------------------------------------------------------------
@pytest.mark.parametrize("et, expected", [
    ("2026-10-03 12:00", False),   # Saturday
    ("2026-10-04 17:59", False),   # Sunday before open
    ("2026-10-04 18:00", True),    # Sunday open
    ("2026-10-05 17:30", False),   # daily break
    ("2026-10-05 18:05", True),
    ("2026-10-09 16:59", True),    # Friday before close
    ("2026-10-09 17:00", False),   # Friday close
])
def test_cme_hours(et, expected):
    from zoneinfo import ZoneInfo
    at = datetime.strptime(et, "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo("America/New_York"))
    assert cme_open(at) is expected


class FakePipeline:
    def __init__(self):
        self.last_seen = {}


async def test_health_quiet_alerts_once_per_episode(storage):
    now = [datetime(2026, 10, 6, 14, 0, tzinfo=UTC)]  # Tuesday 10:00 ET, market open
    pipeline, notes = FakePipeline(), []

    async def alert(text):
        notes.append(text)
    monitor = HealthMonitor(pipeline=pipeline, storage=storage, listener=OfflineListener(), alert_admin=alert,
                            quiet_minutes={"marketfeed": 30, "financialjuice": 90, "WalterBloomberg": None},
                            all_quiet_minutes=30, clock=lambda: now[0])
    pipeline.last_seen = {"marketfeed": now[0], "financialjuice": now[0], "WalterBloomberg": now[0]}
    now[0] += timedelta(minutes=31)
    pipeline.last_seen["financialjuice"] = now[0]
    await monitor.check()
    assert len(notes) == 1 and "@marketfeed 31분째" in notes[0]
    await monitor.check()
    assert len(notes) == 1                                         # no repeat in the same episode
    pipeline.last_seen["marketfeed"] = now[0]
    await monitor.check()
    now[0] += timedelta(minutes=31)
    await monitor.check()
    assert "@marketfeed" in notes[-2] and "모두" in notes[-1]        # new episode + every core channel quiet


async def test_health_silent_when_market_closed(storage):
    now = datetime(2026, 10, 3, 16, 0, tzinfo=UTC)  # Saturday
    notes = []

    async def alert(text):
        notes.append(text)
    pipeline = FakePipeline()
    pipeline.last_seen = {"marketfeed": now - timedelta(hours=10)}
    monitor = HealthMonitor(pipeline=pipeline, storage=storage, listener=OfflineListener(), alert_admin=alert,
                            quiet_minutes={"marketfeed": 30}, clock=lambda: now)
    assert await monitor.check() == []


async def test_health_dead_letters(storage):
    notes = []

    async def alert(text):
        notes.append(text)
    for i in range(3):
        await storage.dead_letter(-100, "x", "PermanentError")
    monitor = HealthMonitor(pipeline=FakePipeline(), storage=storage, listener=OfflineListener(), alert_admin=alert,
                            quiet_minutes={}, dead_letter_threshold=3)
    await monitor.check()
    assert any("발송 실패 3건" in n for n in notes)


# events --------------------------------------------------------------------
CAL = {"window_minutes": 5, "pre_alert_minutes": 10, "pre_alert": True,
       "weekly": [{"name": "EIA 원유재고", "weekday": "wed", "time": "10:30", "tags": ["CL"]}],
       "weekly_exceptions": [{"name": "EIA 원유재고", "date": "2026-11-25", "moved_to": "2026-11-25 12:00"}],
       "dated": [{"name": "미국 CPI", "at": "2026-10-14 08:30"}]}


def test_weekly_event_follows_dst():
    cal = Calendar(CAL)
    summer = cal.events_between(datetime(2026, 10, 7, 0, 0, tzinfo=UTC), datetime(2026, 10, 8, 0, 0, tzinfo=UTC))
    winter = cal.events_between(datetime(2026, 11, 11, 0, 0, tzinfo=UTC), datetime(2026, 11, 12, 0, 0, tzinfo=UTC))
    assert summer[0].at == datetime(2026, 10, 7, 14, 30, tzinfo=UTC)   # EDT: UTC-4
    assert winter[0].at == datetime(2026, 11, 11, 15, 30, tzinfo=UTC)  # EST: UTC-5


def test_exception_moves_event_and_dated_default_macro():
    cal = Calendar(CAL)
    moved = cal.events_between(datetime(2026, 11, 25, 0, 0, tzinfo=UTC), datetime(2026, 11, 26, 0, 0, tzinfo=UTC))
    assert [e.at.hour for e in moved] == [17]                          # 12:00 EST
    assert cal.active_tags(datetime(2026, 10, 14, 12, 33, tzinfo=UTC)) == {"MACRO"}   # CPI 08:30 EDT +3 min
    assert cal.active_tags(datetime(2026, 10, 14, 12, 40, tzinfo=UTC)) == set()       # +10 min: outside ±5


async def test_event_window_makes_related_post_urgent(storage):
    cal = Calendar(CAL)
    at = datetime(2026, 10, 7, 14, 31, tzinfo=UTC)
    sender = ConsoleSender(stream=io.StringIO())
    notifier = Notifier(sender, RateLimiter(10**6, 10**6), storage)
    await storage.upsert_subscriber(-100, "group", "urgent_only")
    registry = Registry(storage)
    await registry.load()
    pipeline = Pipeline(load_settings(), storage, Deduper(), notifier, registry, Classifier.from_file(),
                        clock=lambda: at, calendar=cal)
    notifier.render_story = pipeline.render_story
    story = await pipeline.handle(RawPost("marketfeed", 1, at, at, "CRUDE STOCKS FALL LESS THAN EXPECTED"))
    assert story.classification.priority == "urgent"
    other = await pipeline.handle(RawPost("marketfeed", 2, at, at, "NATGAS FUTURES EDGE HIGHER"))
    assert other.classification.priority == "relevant"               # NG is not the event's tag


async def test_pre_alert_sent_once_ten_minutes_before(storage):
    now = [datetime(2026, 10, 7, 14, 19, 45, tzinfo=UTC)]            # 10:19:45 ET
    await storage.upsert_subscriber(-100, "group", "relevant")
    await storage.upsert_subscriber(222, "dm", "relevant")
    await storage.update_subscriber(222, tags=["NQ"])                # does not follow CL
    registry = Registry(storage)
    await registry.load()

    class Q:
        def __init__(self):
            self.items = []

        async def submit(self, chat_id, outgoing):
            self.items.append((chat_id, outgoing.text))
    q = Q()
    sched = PreAlertScheduler(calendar=Calendar(CAL), registry=registry, notifier=q, tick_seconds=30,
                              clock=lambda: now[0])
    assert await sched.step() == 1
    assert q.items[0][0] == -100 and "10분 후 <b>EIA 원유재고</b> · 23:30 KST (10:30 ET)" in q.items[0][1]
    now[0] += timedelta(seconds=30)
    assert await sched.step() == 0


# translation ---------------------------------------------------------------
def anthropic_mock(payload, status=200):
    def handler(request):
        body = json.loads(request.content)
        assert body["model"] == "claude-haiku-4-5-20251001" and body["max_tokens"] == 300
        return httpx.Response(status, json=payload)
    return handler


def make_translator(handler):
    import anthropic
    t = Translator("sk-test", "claude-haiku-4-5-20251001")
    t.client = anthropic.AsyncAnthropic(api_key="sk-test", max_retries=0,
                                        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    return t


MESSAGE = {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-haiku-4-5-20251001",
           "content": [{"type": "text", "text": "OPEC+ 대표단: 기존 생산 할당 유지 전망\n(부연)"}],
           "stop_reason": "end_turn", "stop_sequence": None, "usage": {"input_tokens": 20, "output_tokens": 15}}


async def test_translator_returns_first_line():
    t = make_translator(anthropic_mock(MESSAGE))
    assert await t.summarize("OPEC+ likely to stick with plan") == "OPEC+ 대표단: 기존 생산 할당 유지 전망"


async def test_translator_refusal_and_errors_return_none():
    refusal = dict(MESSAGE, stop_reason="refusal", content=[])
    assert await make_translator(anthropic_mock(refusal)).summarize("x") is None
    error = {"type": "error", "error": {"type": "api_error", "message": "boom"}}
    assert await make_translator(anthropic_mock(error, 500)).summarize("x") is None


async def test_summary_is_added_by_edit_after_original(storage):
    class FakeTranslator:
        async def summarize(self, text):
            await asyncio.sleep(0)
            return "OPEC+ 할당 유지 전망"
    sender = ConsoleSender(stream=io.StringIO())
    notifier = Notifier(sender, RateLimiter(10**6, 10**6), storage)
    await storage.upsert_subscriber(-100, "group", "all")
    registry = Registry(storage)
    await registry.load()
    now = datetime.now(UTC)
    pipeline = Pipeline(load_settings(), storage, Deduper(), notifier, registry, Classifier.from_file(),
                        translator=FakeTranslator())
    notifier.render_story = pipeline.render_story
    await pipeline.handle(RawPost("financialjuice", 1, now, now, "OPEC+ likely to stick with plan|FJ"))
    await notifier.drain()                                           # original goes out first, no summary
    assert "🇰🇷" not in sender.sent[0][2]
    await asyncio.gather(*pipeline.background)
    assert sender.sent[-1][0].startswith("edit") and "🇰🇷 OPEC+ 할당 유지 전망" in sender.sent[-1][2]


def test_shipped_calendar_holiday_moves_and_macro_dates():
    cal = Calendar.from_file()
    week = cal.events_between(datetime(2026, 10, 12, 0, 0, tzinfo=UTC), datetime(2026, 10, 17, 0, 0, tzinfo=UTC))
    got = [(e.name, e.at.strftime("%m-%d %H:%M")) for e in week]
    assert ("API 원유재고", "10-14 20:30") in got           # Wed 16:30 EDT after Columbus Day
    assert ("EIA 원유재고", "10-15 16:00") in got           # Thu 12:00 EDT
    assert ("미국 CPI(9월)", "10-14 12:30") in got
    assert ("EIA 천연가스 재고", "10-15 14:30") in got       # unchanged Thursday 10:30
    assert not any(n == "EIA 원유재고" and t.startswith("10-14") for n, t in got)


def test_find_chat_lists_groups_newest_first():
    from src.find_chat import chats_from_updates
    updates = [
        {"update_id": 1, "my_chat_member": {"chat": {"id": -1001, "type": "supergroup", "title": "팀 알림"}}},
        {"update_id": 2, "message": {"chat": {"id": 555, "type": "private", "first_name": "Kim"}}},
        {"update_id": 3, "message": {"chat": {"id": -1001, "type": "supergroup", "title": "팀 알림"}}},
        {"update_id": 4, "message": {"chat": {"id": -42, "type": "group", "title": "테스트"}}},
    ]
    chats = chats_from_updates(updates)
    assert [c["id"] for c in chats] == [-42, -1001, 555]
    assert chats[1]["title"] == "팀 알림"


async def test_fallback_sends_stale_backlog_through_catch_up(storage):
    # After downtime the preview holds posts hours old: they must go through the catch-up rule
    # (recent ones individually, older ones as one summary), not as one alert each.
    page = FIXTURE.read_text(encoding="utf-8")
    individual, batches = [], []

    async def on_post(post):
        individual.append(post)

    async def on_catch_up(posts):
        batches.append(posts)

    def handler(request):
        return httpx.Response(200, text=page)
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    scraper = FallbackScraper(storage=storage, on_post=on_post, on_catch_up=on_catch_up, client=client)
    await storage.set_baseline("TheKobeissiLetter", 8075)
    assert await scraper.poll_channel("TheKobeissiLetter") == 3        # fixture posts are from 2026-09-30
    assert individual == [] and [p.msg_id for p in batches[0]] == [8076, 8077, 8078]

    fresh = FallbackScraper(storage=storage, on_post=on_post, on_catch_up=on_catch_up,
                            catch_up_minutes=10**8, client=client)     # every post counts as recent
    await storage.db.execute("UPDATE channels SET last_message_id=8077")
    assert await fresh.poll_channel("TheKobeissiLetter") == 1
    assert [p.msg_id for p in individual] == [8078] and len(batches) == 1
    await client.aclose()


async def test_deactivated_dry_run_chat_gets_no_alerts(storage):
    await storage.upsert_subscriber(0, "group", "relevant")             # left behind by a dry-run
    await storage.upsert_subscriber(-1001, "group", "relevant")
    await storage.deactivate_subscriber(0)
    registry = Registry(storage)
    await registry.load()
    assert set(registry.by_chat) == {-1001}


async def test_alerts_tagged_only_with_muted_products_reach_nobody(storage):
    from src.classifier import Classification, RELEVANT, URGENT
    await storage.upsert_subscriber(-1001, "group", "all")
    registry = Registry(storage, muted_products=["NG", "GC", "SI"])
    await registry.load()
    for tags in (["GC"], ["SI"], ["NG"], ["GC", "SI"], ["NG", "GC", "SI"]):
        assert registry.recipients(Classification(tags, URGENT)) == []        # urgent or not
    for tags in (["CL"], ["NQ"], ["MACRO"], ["GC", "MACRO"], ["CL", "NG"], ["NQ", "SI"], []):
        assert registry.recipients(Classification(tags, RELEVANT)) == [-1001]


async def test_pre_alert_for_muted_product_is_not_sent(storage):
    await storage.upsert_subscriber(-1001, "group", "relevant")
    registry = Registry(storage, muted_products=load_settings().muted_products)
    await registry.load()
    from src.classifier import Classification, RELEVANT
    assert load_settings().muted_products == ["NG", "GC", "SI"]
    assert registry.recipients(Classification(["NG"], RELEVANT)) == []       # EIA 천연가스 재고
    assert registry.recipients(Classification(["CL"], RELEVANT)) == [-1001]  # EIA 원유재고
