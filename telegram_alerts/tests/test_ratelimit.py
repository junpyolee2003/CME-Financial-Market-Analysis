from datetime import datetime, timezone

import pytest

from src.models import Outgoing, RawPost, Story
from src.notifier import Notifier, PermanentError, RetryAfter
from src.ratelimit import RateLimiter, TokenBucket
from src.storage import Storage


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class FakeSender:
    def __init__(self, fail_with=None):
        self.sent, self.edits = [], []
        self.fail_with = list(fail_with or [])

    async def send_text(self, chat_id, html):
        if self.fail_with:
            raise self.fail_with.pop(0)
        self.sent.append((chat_id, html))
        return len(self.sent)

    async def edit_text(self, chat_id, message_id, html):
        self.edits.append((chat_id, message_id, html))


def outgoing(i, urgent=False):
    at = datetime.now(timezone.utc)
    s = Story(i, RawPost("financialjuice", i, at, at, f"headline {i}"), "", frozenset(), False, [])
    return Outgoing(s, f"alert {i}", None, urgent, {})


@pytest.fixture
async def storage():
    db = await Storage(":memory:").open()
    yield db
    await db.close()


def test_bucket_refills_over_time():
    clock = Clock()
    bucket = TokenBucket(2, 1.0, clock)
    bucket.take(); bucket.take()
    assert not bucket.available()
    clock.t = 1.0
    assert bucket.available()


def test_group_limit_twenty_per_minute():
    clock = Clock()
    limiter = RateLimiter(20, 30, clock)
    assert sum(limiter.try_acquire(-100) for _ in range(25)) == 20
    clock.t = 3.0  # one token per 3 s
    assert limiter.try_acquire(-100) and not limiter.try_acquire(-100)


def test_global_limit_thirty_per_second():
    limiter = RateLimiter(20, 30, Clock())
    assert sum(limiter.try_acquire(chat) for chat in range(40)) == 30


async def test_over_limit_items_are_bundled_and_urgent_goes_through(storage):
    clock = Clock()
    sender = FakeSender()
    notifier = Notifier(sender, RateLimiter(20, 30, clock), storage, bundle_seconds=5)
    for i in range(1, 26):
        await notifier.submit(-100, outgoing(i))
    await notifier.submit(-100, outgoing(99, urgent=True))
    while not notifier.queue.empty():
        await notifier._dispatch(notifier.queue.get_nowait())
    assert len(sender.sent) == 21                       # 20 in budget + the urgent one
    assert sender.sent[-1][1] == "alert 99"
    assert len(notifier.pending[-100]) == 5
    await notifier.flush()                              # no budget yet: stays pending
    assert len(sender.sent) == 21
    clock.t = 10.0
    await notifier.flush()
    assert len(sender.sent) == 22                       # five alerts in one bundled message
    assert all(f"alert {i}" in sender.sent[-1][1] for i in range(21, 26))


async def test_retry_after_is_honoured(storage, monkeypatch):
    slept = []

    async def fake_sleep(seconds):
        slept.append(seconds)
    monkeypatch.setattr("src.notifier.asyncio.sleep", fake_sleep)
    sender = FakeSender(fail_with=[RetryAfter(7)])
    notifier = Notifier(sender, RateLimiter(20, 30, Clock()), storage)
    await notifier.submit(-100, outgoing(1))
    await notifier._dispatch(notifier.queue.get_nowait())
    assert slept == [7] and len(sender.sent) == 1


async def test_permanent_failure_goes_to_dead_letter(storage):
    notifier = Notifier(FakeSender(fail_with=[PermanentError("chat not found")]), RateLimiter(20, 30, Clock()), storage)
    await notifier.submit(-100, outgoing(1))
    await notifier._dispatch(notifier.queue.get_nowait())
    async with storage.db.execute("SELECT chat_id, error FROM dead_letter") as cur:
        rows = await cur.fetchall()
    assert rows == [(-100, "PermanentError: chat not found")]
