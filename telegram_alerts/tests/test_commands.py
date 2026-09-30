from datetime import datetime, timedelta, timezone

import pytest

from src.classifier import Classification, Classifier, OTHER, RELEVANT, URGENT
from src.commands import Commands, Context
from src.storage import Storage
from src.subscribers import Registry, Subscriber

ADMIN, TEAM = 111, -1001


class FakeNotifier:
    def __init__(self):
        self.submitted = []

    async def submit(self, chat_id, outgoing):
        self.submitted.append((chat_id, outgoing))


@pytest.fixture
async def env():
    storage = await Storage(":memory:").open()
    registry = Registry(storage)
    admin_notes = []

    async def alert_admin(text):
        admin_notes.append(text)
    commands = Commands(storage=storage, registry=registry, classifier=Classifier.from_file(), notifier=FakeNotifier(),
                        admin_id=ADMIN, team_chat_id=TEAM, alert_admin=alert_admin)
    yield commands, storage, registry, admin_notes
    await storage.close()


def dm(user=222, args=""):
    return Context(user, user, "private", args)


# routing rules ------------------------------------------------------------
NOW = datetime(2026, 10, 1, tzinfo=timezone.utc)


@pytest.mark.parametrize("mode, priority, tags, expected", [
    ("relevant", RELEVANT, ["CL"], True),
    ("relevant", OTHER, [], False),
    ("all", OTHER, [], True),
    ("urgent_only", RELEVANT, ["CL"], False),
    ("urgent_only", URGENT, ["CL"], True),
    ("relevant", RELEVANT, ["NQ"], False),        # product not chosen
    ("relevant", RELEVANT, ["MACRO"], True),      # macro reaches everyone
    ("urgent_only", URGENT, [], True),            # untagged urgent print reaches everyone
    ("relevant", RELEVANT, ["NQ", "CL"], True),   # any overlap is enough
])
def test_subscriber_filter(mode, priority, tags, expected):
    sub = Subscriber(1, "dm", mode, ["CL", "GC"])
    assert sub.wants(Classification(tags, priority), NOW) is expected


def test_mute_blocks_everything_until_expiry():
    sub = Subscriber(1, "dm", "all", ["CL"], muted_until=NOW + timedelta(minutes=5))
    assert not sub.wants(Classification(["CL"], URGENT), NOW)
    assert sub.wants(Classification(["CL"], URGENT), NOW + timedelta(minutes=6))


# commands -----------------------------------------------------------------
async def test_start_mode_tags_mute_stop(env):
    commands, storage, registry, notes = env
    reply = await commands.start(dm())
    assert "구독을 시작" in reply and notes == ["👤 새 DM 구독자: 222"]
    assert "urgent_only" in await commands.mode(dm(args="urgent_only"))
    assert registry.by_chat[222].mode == "urgent_only"
    assert "GC SI" in await commands.tags(dm(args="si, gc"))
    assert registry.by_chat[222].tags == ["GC", "SI"]
    assert "30분" in await commands.mute(dm(args="30"))
    assert registry.by_chat[222].muted_until is not None
    assert "해제" in await commands.mute(dm(args="0"))
    await commands.stop(dm())
    assert 222 not in registry.by_chat


async def test_invalid_arguments(env):
    commands, *_ = env
    await commands.start(dm())
    assert "사용법" in await commands.mode(dm(args="loud"))
    assert "XX" in await commands.tags(dm(args="CL XX"))
    assert "사용법" in await commands.mute(dm(args="-5"))


async def test_commands_require_start(env):
    commands, *_ = env
    assert "먼저 /start" in await commands.mode(dm(args="all"))


async def test_group_settings_are_admin_only(env):
    commands, _, registry, _ = env
    member = Context(TEAM, 333, "supergroup", "all")
    await commands.start(member)                       # team group may be started by anyone
    assert TEAM in registry.by_chat
    assert "관리자만" in await commands.mode(member)
    assert "all" in await commands.mode(Context(TEAM, ADMIN, "supergroup", "all"))
    stranger_group = Context(-2002, 333, "group", "")
    assert "등록되어 있지 않습니다" in await commands.start(stranger_group)


async def test_kw_is_admin_only_and_persists(env):
    commands, storage, *_ = env
    assert "관리자만" in await commands.kw(dm(args="add CL Strait of Hormuz"))
    reply = await commands.kw(Context(ADMIN, ADMIN, "private", "add CL Strait of Hormuz"))
    assert "추가" in reply
    assert "CL" in commands.classifier.tags("Tankers avoid Strait of Hormuz")
    assert await storage.overrides() == [("CL", "Strait of Hormuz", "add")]


async def test_test_command_queues_urgent_alert(env):
    commands, *_ = env
    assert await commands.test(dm()) is None
    chat_id, outgoing = commands.notifier.submitted[0]
    assert chat_id == 222 and outgoing.urgent and outgoing.text.startswith("🔴 [CL] (테스트)")


async def test_status_lists_channels(env):
    commands, storage, *_ = env
    assert "기록이 없습니다" in await commands.status(dm())
    await storage.set_baseline("marketfeed", 10)
    assert "@marketfeed" in await commands.status(dm())
