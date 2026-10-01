import io
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from pydantic import SecretStr

from src.classifier import Classifier
from src.config import Secrets, load_settings
from src.dedupe import Deduper
from src.models import RawPost
from src.notifier import ConsoleSender, Notifier
from src.pipeline import Pipeline
from src.ratelimit import RateLimiter
from src.replay import replay_posts
from src.storage import Storage
from src.subscribers import Registry

SAMPLES = Path(__file__).parent / "fixtures" / "samples.jsonl"
NOW = datetime(2026, 10, 1, 13, 0, tzinfo=timezone.utc)


@pytest.fixture
async def setup():
    storage = await Storage(":memory:").open()
    sender = ConsoleSender(stream=io.StringIO())
    notifier = Notifier(sender, RateLimiter(10**6, 10**6), storage)
    await storage.upsert_subscriber(-100, "group", "all")  # "all" so every sample is delivered
    registry = Registry(storage)
    await registry.load()
    pipeline = Pipeline(load_settings(), storage, Deduper(), notifier, registry, Classifier.from_file(),
                        clock=lambda: NOW)
    notifier.render_story = pipeline.render_story
    yield pipeline, notifier, sender, storage
    await storage.close()


def post(text, channel="financialjuice", minutes_ago=0.0, msg_id=1):
    at = NOW - timedelta(minutes=minutes_ago)
    return RawPost(channel, msg_id, at, at, text)


async def test_replay_sends_one_alert_per_story_and_edits_duplicates(setup, capsys):
    pipeline, notifier, sender, _ = setup
    for p in replay_posts(SAMPLES):
        await pipeline.handle(p)
        await notifier.drain()
    sends = [s for s in sender.sent if s[0] == "send"]
    edits = [s for s in sender.sent if s[0].startswith("edit")]
    st = pipeline.stats
    assert (st["posts"], st["stories"], st["duplicates"], st["skipped_seen"]) == (53, 37, 16, 0)
    assert st["urgent"] + st["relevant"] + st["other"] == 37
    assert len(sends) == 37 and len(edits) == 13  # 3 duplicates were same-channel reposts


async def test_relevant_mode_skips_other(setup):
    pipeline, notifier, sender, storage = setup
    await storage.update_subscriber(-100, mode="relevant")
    await pipeline.registry.load()
    await pipeline.handle(post("UK mortgage approvals 55K", msg_id=1))
    await pipeline.handle(post("Brent crude settles at $102", msg_id=2))
    await notifier.drain()
    assert len(sender.sent) == 1 and sender.sent[0][2].startswith("🟡 [CL]")
    async with storage.db.execute("SELECT priority, tags FROM posts ORDER BY msg_id") as cur:
        assert await cur.fetchall() == [("other", "[]"), ("relevant", '["CL"]')]


async def test_urgent_flag_reaches_notifier(setup):
    pipeline, notifier, _, _ = setup
    await pipeline.handle(post("US CPI YOY ACTUAL 3.2% (FORECAST 3.1%)", msg_id=3))
    job = notifier.queue.get_nowait()
    assert job.outgoing.urgent and job.outgoing.text.startswith("🔴 [MACRO]")


async def test_same_message_twice_is_ignored(setup):
    pipeline, notifier, sender, _ = setup
    await pipeline.handle(post("Gold hits record"))
    await pipeline.handle(post("Gold hits record"))  # e.g. Telethon and catch-up overlap
    await notifier.drain()
    assert pipeline.stats["skipped_seen"] == 1 and len(sender.sent) == 1


async def test_latency_is_shown_from_channel_timestamp(setup):
    pipeline, notifier, sender, _ = setup
    await pipeline.handle(post("Oil jumps", minutes_ago=0.05))  # posted 3 s before NOW
    await notifier.drain()
    assert "지연 3.0s" in sender.sent[0][2]


async def test_catch_up_splits_recent_and_old(setup):
    pipeline, notifier, sender, storage = setup
    missed = [post(f"Oil headline {i}", minutes_ago=90 - i, msg_id=i) for i in range(5)]
    missed.append(post("UK mortgage approvals 55K", minutes_ago=80, msg_id=50))  # other: not in summary
    missed += [post("Saudi Aramco raises October OSP to Asia", minutes_ago=10, msg_id=100),
               post("Nvidia shares slide in premarket trading", minutes_ago=1, msg_id=101)]
    await pipeline.handle_catch_up(missed)
    await notifier.drain()
    bodies = [s[2] for s in sender.sent]
    assert "놓친 글 5건" in bodies[0] and "mortgage" not in bodies[0]
    assert "Saudi Aramco" in bodies[1] and "Nvidia" in bodies[2] and len(bodies) == 3
    assert await storage.last_message_id("financialjuice") == 101


async def test_storage_tracks_last_message_id(setup):
    pipeline, notifier, _, storage = setup
    await pipeline.handle(post("A", msg_id=7))
    await pipeline.handle(post("B totally different", msg_id=5))  # late arrival must not move the pointer back
    assert await storage.last_message_id("financialjuice") == 7


def test_secrets_never_appear_in_repr():
    secrets = Secrets(api_id=1, api_hash=SecretStr("hash-value"), session_string=SecretStr("1Aabc-session"),
                      bot_token=SecretStr("123:token"), team_chat_id=-100)
    text = repr(secrets) + str(secrets)
    assert "1Aabc-session" not in text and "123:token" not in text and "hash-value" not in text


def test_settings_load_channels():
    assert load_settings().channels == ["financialjuice", "marketfeed", "WalterBloomberg",
                                        "TheKobeissiLetter", "investinglivenews"]


def test_blank_env_values_mean_not_set(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("API_ID=\nTEAM_CHAT_ID=\nBOT_TOKEN=\n", encoding="utf-8")
    secrets = Secrets(_env_file=env)
    assert secrets.api_id is None and secrets.team_chat_id is None
    assert set(secrets.missing_for_live()) == {"API_ID", "API_HASH", "SESSION_STRING", "BOT_TOKEN", "TEAM_CHAT_ID"}
