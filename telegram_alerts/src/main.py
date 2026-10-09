"""Entry point.

    python -m src.main                      live: Telethon → Bot API
    python -m src.main --dry-run            live collection, alerts printed to the console
                                            (without Telethon credentials: web-preview fallback only)
    python -m src.main --dry-run --replay tests/fixtures/samples.jsonl
                                            no Telegram at all
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import signal
import sys
from datetime import datetime, timezone
from pathlib import Path

from src.classifier import Classifier
from src.commands import Commands, build_router
from src.config import Secrets, load_settings
from src.dedupe import Deduper
from src.notifier import BotSender, ConsoleSender, Notifier
from src.pipeline import Pipeline
from src.ratelimit import RateLimiter
from src.replay import replay_posts
from src.storage import Storage
from src.subscribers import Registry

log = logging.getLogger("alerts")
DRY_RUN_CHAT = 0


def setup_logging() -> None:
    # Windows consoles default to cp949 here; alerts contain emoji and Korean.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        stream=sys.stderr)
    for noisy in ("telethon", "aiogram", "httpx", "anthropic"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


async def run_replay(path: Path) -> int:
    settings = load_settings()
    storage = await Storage(":memory:").open()
    try:
        sender = ConsoleSender()
        limiter = RateLimiter(10**6, 10**6)  # replay measures the pipeline, not Telegram's limits
        notifier = Notifier(sender, limiter, storage, bundle_seconds=settings.ratelimit.bundle_seconds)
        deduper = Deduper(settings.dedupe.window_minutes, settings.dedupe.threshold, await storage.next_story_id())
        await storage.upsert_subscriber(DRY_RUN_CHAT, "group", settings.team_default_mode)
        registry = Registry(storage, settings.muted_products)
        await registry.load()
        pipeline = Pipeline(settings, storage, deduper, notifier, registry, Classifier.from_file())
        notifier.render_story = pipeline.render_story
        for post in replay_posts(path):
            post.received_at = datetime.now(timezone.utc)
            await pipeline.handle(post)
            await notifier.drain()
    finally:
        await storage.close()  # aiosqlite's worker thread keeps the process alive until closed
    sends = sum(1 for kind, _, _ in sender.sent if kind == "send")
    edits = sum(1 for kind, _, _ in sender.sent if kind.startswith("edit"))
    st = pipeline.stats
    print(f"\n=== replay summary (team mode={settings.team_default_mode}): posts={st['posts']} "
          f"stories={st['stories']} duplicates={st['duplicates']} urgent={st['urgent']} "
          f"relevant={st['relevant']} other={st['other']} not_sent={st['no_recipient']} "
          f"sent={sends} edits={edits}", flush=True)
    return 0


async def run_live(dry_run: bool, for_seconds: float | None = None) -> int:
    from src.events import Calendar
    from src.fallback_scraper import FallbackScraper
    from src.health import HealthMonitor
    from src.listener import Listener, OfflineListener
    from src.scheduler import PreAlertScheduler
    from src.supervisor import Supervisor
    from src.translator import Translator

    settings = load_settings()
    secrets = Secrets()
    missing = secrets.missing_for_live()
    telethon_missing = [m for m in missing if m in {"API_ID", "API_HASH", "SESSION_STRING"}]
    delivery_missing = [m for m in missing if m in {"BOT_TOKEN", "TEAM_CHAT_ID"}]
    if not dry_run and delivery_missing:
        log.error("missing in .env: %s (README '최초 설정' 참고)", ", ".join(delivery_missing))
        return 2
    if telethon_missing:
        # Without a user session the service still runs: every channel comes from the 15 s web preview.
        log.warning("no Telethon credentials (%s): web-preview fallback only (about 15 s slower)",
                    ", ".join(telethon_missing))
    storage = await Storage(settings.database_path).open()
    sender = ConsoleSender() if dry_run else BotSender(secrets.bot_token.get_secret_value())
    tasks: list[asyncio.Task] = []
    fallback = translator = None
    code = 0

    async def alert_admin(text: str) -> None:
        log.warning("admin: %s", text)
        if dry_run or not secrets.admin_chat_id:
            return
        try:
            await sender.send_text(secrets.admin_chat_id, text)
        except Exception as exc:
            log.error("admin alert failed: %s", type(exc).__name__)

    try:
        limiter = RateLimiter(settings.ratelimit.per_chat_per_minute, settings.ratelimit.global_per_second)
        notifier = Notifier(sender, limiter, storage, bundle_seconds=settings.ratelimit.bundle_seconds)
        deduper = Deduper(settings.dedupe.window_minutes, settings.dedupe.threshold, await storage.next_story_id())
        team = DRY_RUN_CHAT if dry_run else secrets.team_chat_id
        await storage.upsert_subscriber(team, "group", settings.team_default_mode)
        if not dry_run:  # chat 0 is the console placeholder of dry-run; Telegram rejects it
            await storage.deactivate_subscriber(DRY_RUN_CHAT)
        registry = Registry(storage, settings.muted_products)
        await registry.load()
        if dry_run:  # console only: ignore DM subscribers stored by a live run
            registry.by_chat = {k: v for k, v in registry.by_chat.items() if k == DRY_RUN_CHAT}
        classifier = Classifier.from_file(overrides=await storage.overrides())
        calendar = Calendar.from_file()
        if settings.translation.enabled:
            if secrets.anthropic_api_key:
                translator = Translator(secrets.anthropic_api_key.get_secret_value(), settings.translation.model,
                                        settings.translation.timeout_seconds)
            else:
                log.warning("translation enabled but ANTHROPIC_API_KEY is missing: translation off")
        pipeline = Pipeline(settings, storage, deduper, notifier, registry, classifier,
                            calendar=calendar, translator=translator)
        notifier.render_story = pipeline.render_story

        if telethon_missing:
            listener = OfflineListener()
        else:
            listener = Listener(api_id=secrets.api_id, api_hash=secrets.api_hash.get_secret_value(),
                                session=secrets.session_string.get_secret_value(), channels=settings.channels,
                                storage=storage, on_post=pipeline.handle, on_catch_up=pipeline.handle_catch_up,
                                alert_admin=alert_admin, max_catch_up=settings.catch_up.max_messages)
        fallback = FallbackScraper(storage=storage, on_post=pipeline.handle, on_catch_up=pipeline.handle_catch_up,
                                   catch_up_minutes=settings.catch_up.individual_minutes,
                                   poll_seconds=settings.fallback.poll_seconds)
        supervisor = Supervisor(listener=listener, fallback=fallback, channels=settings.channels,
                                alert_admin=alert_admin, grace_seconds=settings.fallback.grace_seconds)
        health = HealthMonitor(pipeline=pipeline, storage=storage, listener=listener, alert_admin=alert_admin,
                               quiet_minutes=settings.health.quiet_minutes,
                               all_quiet_minutes=settings.health.all_quiet_minutes,
                               dead_letter_threshold=settings.health.dead_letter_threshold)
        scheduler = PreAlertScheduler(calendar=calendar, registry=registry, notifier=notifier,
                                      tz=settings.format.timezone)
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, stop.set)
            except NotImplementedError:  # Windows: Ctrl+C arrives as KeyboardInterrupt instead
                pass
        if for_seconds:
            loop.call_later(for_seconds, stop.set)
        await alert_admin(f"✅ 알림 서비스 시작 ({'dry-run' if dry_run else 'live'}, 채널 {len(settings.channels)}개, "
                          f"번역 {'on' if translator else 'off'})")
        tasks = [asyncio.create_task(notifier.run(), name="notifier"),
                 asyncio.create_task(listener.run(), name="listener"),
                 asyncio.create_task(fallback.run(), name="fallback"),
                 asyncio.create_task(supervisor.run(), name="supervisor"),
                 asyncio.create_task(health.run(), name="health"),
                 asyncio.create_task(scheduler.run(), name="scheduler"),
                 asyncio.create_task(stop.wait(), name="stop")]
        if not dry_run:
            from aiogram import Dispatcher
            commands = Commands(storage=storage, registry=registry, classifier=classifier, notifier=notifier,
                                admin_id=secrets.admin_chat_id, team_chat_id=secrets.team_chat_id,
                                tz=settings.format.timezone, alert_admin=alert_admin)
            dispatcher = Dispatcher()
            dispatcher.include_router(build_router(commands))
            tasks.append(asyncio.create_task(dispatcher.start_polling(sender.bot, handle_signals=False),
                                             name="commands"))
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            if task.get_name() != "stop" and task.exception():
                code = 1
                log.error("%s stopped: %s", task.get_name(), type(task.exception()).__name__)
                await alert_admin(f"❌ {task.get_name()} 작업이 중단되어 서비스를 멈춥니다: "
                                  f"{type(task.exception()).__name__}")
        if dry_run:
            st = pipeline.stats
            print(f"\n=== dry-run summary: posts={st['posts']} stories={st['stories']} duplicates={st['duplicates']} "
                  f"urgent={st['urgent']} relevant={st['relevant']} other={st['other']} "
                  f"fallback_channels={sorted(fallback.channels)}", flush=True)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if tasks:
            await notifier.drain()
            await alert_admin("⏹ 알림 서비스 종료")
        if isinstance(sender, BotSender):
            await sender.close()
        if fallback:
            await fallback.close()
        if translator:
            await translator.close()
        await storage.close()
    return code


def main() -> int:
    parser = argparse.ArgumentParser(description="Telegram market alert relay")
    parser.add_argument("--dry-run", action="store_true", help="print alerts instead of sending")
    parser.add_argument("--replay", type=Path, help="JSONL of posts; requires --dry-run, no Telegram needed")
    parser.add_argument("--for-seconds", type=float, help="stop after N seconds (testing)")
    args = parser.parse_args()
    setup_logging()
    if args.replay and not args.dry_run:
        parser.error("--replay requires --dry-run")
    try:
        if args.replay:
            return asyncio.run(run_replay(args.replay if args.replay.is_absolute() else Path.cwd() / args.replay))
        return asyncio.run(run_live(args.dry_run, args.for_seconds))
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
