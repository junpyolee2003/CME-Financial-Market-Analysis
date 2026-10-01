"""Official user API only. No Bot API ingestion, scraping, or LLM calls."""
import argparse
import asyncio
import contextlib
import getpass
import json
import logging
import os
import re
from pathlib import Path
import sqlite3
import subprocess
import urllib.request
from datetime import datetime, timezone
from dotenv import load_dotenv
from redis.asyncio import Redis
from telethon import TelegramClient, events, functions, types, errors

CHANNELS = ("WalterBloomberg", "FinancialJuice")
HEALTH_KEY = "macro:telegram:health"
STREAM = "macro:telegram:inbox"
log = logging.getLogger("telegram_ingestion")

def utcnow():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")

def envelope(channel, message):
    text = (message.raw_text or "").strip()
    if channel not in CHANNELS or not text or message.id <= 0:
        return None
    return {"telegramMessageId": message.id, "channelName": channel, "text": text,
            "publishedAt": message.date.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
            "receivedAt": utcnow(), "messageUrl": f"https://t.me/{channel}/{message.id}"}

def secure_directory(path):
    if path == Path(path.anchor):
        raise ValueError("Session directory cannot be a filesystem root")
    if path.exists():
        allowed = (".session", ".session-journal", ".session-wal", ".session-shm", ".session.lock")
        if any(entry.is_dir() or not (entry.name.endswith(allowed) or entry.name in
               ("outbox.sqlite3", "outbox.sqlite3-wal", "outbox.sqlite3-shm", "local-outbox.sqlite3", "local-outbox.sqlite3-wal", "local-outbox.sqlite3-shm")) for entry in path.iterdir()):
            raise ValueError("Use a dedicated session directory without unrelated files")
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name == "nt":
        # Use the ASCII SID instead of decoding a localized Windows account name.
        output = subprocess.check_output(["whoami", "/user", "/fo", "csv", "/nh"])
        match = re.search(rb"S-1-(?:\d+-)+\d+", output)
        if not match:
            raise RuntimeError("Unable to resolve Windows user SID for private session storage")
        identity = "*" + match.group().decode("ascii")
        subprocess.run(["icacls", str(path), "/inheritance:r", "/grant:r", f"{identity}:(OI)(CI)F"],
                       check=True, capture_output=True)
    else:
        path.chmod(0o700)

def configuration():
    load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)
    if os.getenv("NEWS_SOURCE", "telegram") != "telegram":
        raise ValueError("Ingestion requires NEWS_SOURCE=telegram; mock never connects to Telegram")
    api_id = os.getenv("TELEGRAM_API_ID", "")
    api_hash = os.getenv("TELEGRAM_API_HASH", "")
    if not api_id.isdigit() or int(api_id) <= 0 or len(api_hash) != 32:
        raise ValueError("Set TELEGRAM_API_ID and TELEGRAM_API_HASH from my.telegram.org")
    base = Path(os.getenv("LOCALAPPDATA", str(Path.home() / ".local/share"))) / "MacroTerminal" / "telegram"
    session_value = os.getenv("TELEGRAM_SESSION") or "account.session"
    session = Path(os.path.expandvars(session_value)).expanduser()
    # A simple Telethon session name belongs in the private account directory,
    # not the current project (which may be synced by OneDrive).
    if not session.is_absolute() and session.parent == Path("."):
        session = base / session
    session = session.resolve()
    if os.getenv("PROCESSING_BACKEND") == "postgres":
        root = Path(os.getenv("RAILWAY_VOLUME_MOUNT_PATH", "/data")).resolve()
        if not session.is_relative_to(root):
            raise ValueError("Production TELEGRAM_SESSION must be inside the mounted persistent volume")
    if session.suffix != ".session":
        session = Path(str(session) + ".session")
    if session.parent in (Path.home(), Path.cwd(), Path.cwd().parent):
        raise ValueError("TELEGRAM_SESSION must use a dedicated private directory")
    secure_directory(session.parent)
    return int(api_id), api_hash, session

class Spool:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("CREATE TABLE IF NOT EXISTS outbox (id TEXT PRIMARY KEY, payload TEXT NOT NULL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS cursor (channel TEXT PRIMARY KEY, message_id INTEGER NOT NULL)")
        self.db.commit()

    def put(self, payload):
        if payload:
            key = f'{payload["channelName"]}-{payload["telegramMessageId"]}'
            self.db.execute("INSERT OR IGNORE INTO outbox VALUES (?, ?)", (key, json.dumps(payload)))
            self.db.commit()

    def cursor(self, channel):
        row = self.db.execute("SELECT message_id FROM cursor WHERE channel=?", (channel,)).fetchone()
        return row[0] if row else 0

    def checkpoint(self, channel, message_id):
        self.db.execute("INSERT INTO cursor VALUES (?, ?) ON CONFLICT(channel) DO UPDATE SET message_id=max(message_id, excluded.message_id)", (channel, message_id))
        self.db.commit()

@contextlib.contextmanager
def exclusive_session(session):
    handle = open(str(session) + ".lock", "a+b")
    try:
        handle.write(b"0")
        handle.flush()
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        handle.close()

async def run(command, api_id, api_hash, session):
    client = TelegramClient(str(session), api_id, api_hash, auto_reconnect=True,
                            request_retries=3, flood_sleep_threshold=60)
    redis = Redis.from_url(os.getenv("REDIS_URL", "redis://localhost:6379"), decode_responses=True,
                          socket_connect_timeout=2, socket_timeout=3)
    local = os.getenv("PROCESSING_BACKEND") == "local"
    started_at = datetime.now(timezone.utc)
    def local_post(route, payload):
        port = int(os.getenv("LOCAL_SERVICE_PORT", "3101"))
        token = os.getenv("LOCAL_INGEST_TOKEN", "")
        if len(token) < 32:
            raise RuntimeError("Use Start-Local.ps1 to supply the local service token")
        request = urllib.request.Request(f"http://127.0.0.1:{port}{route}", data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"}, method="POST")
        # Do not send local authorization through system proxies.
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=10) as response:
            return json.load(response)
    spool = None
    tasks = []
    state = {"connected": False, "sources": {c: False for c in CHANNELS},
             "lastMessageReceivedAt": None, "checkedAt": utcnow()}

    async def health(connected):
        state.update(connected=connected, checkedAt=utcnow())
        if local:
            await asyncio.to_thread(local_post, "/heartbeat", state)
        else:
            await redis.set(HEALTH_KEY, json.dumps(state), ex=15)

    try:
        if command == "login":
            await client.start(phone=lambda: input("Telegram phone (+country code): "),
                               code_callback=lambda: getpass.getpass("Telegram login code: "),
                               password=lambda: getpass.getpass("Telegram 2FA password: "))
            log.info("Login complete. Private session saved; credentials not printed.")
            return
        await client.connect()
        if not await client.is_user_authorized():
            raise RuntimeError("Session not authorized. Run: python -m ingestion login")
        entities = {}
        for channel in CHANNELS:
            entity = await client.get_entity(channel)
            if not isinstance(entity, types.Channel) or not entity.broadcast or (entity.username or "").lower() != channel.lower():
                raise RuntimeError(f"Unexpected entity for {channel}; refusing ingestion")
            await client.get_messages(entity, limit=1)
            entities[channel] = entity
            state["sources"][channel] = True
            log.info("channel_resolved channel=%s id=%s", channel, entity.id)
        await client(functions.updates.GetStateRequest())
        if command == "test-connection":
            for channel, entity in entities.items():
                await client.get_messages(entity, limit=1)
                log.info("read_access_verified channel=%s", channel)
            log.info("Connection test passed; this is not a running worker heartbeat.")
            return
        if os.getenv("PROCESSING_BACKEND") == "postgres":
            from .postgres import run_postgres
            await run_postgres(client, entities)
            return
        spool = Spool(session.parent / ("local-outbox.sqlite3" if local else "outbox.sqlite3"))

        @client.on(events.NewMessage(chats=list(entities.values())))
        async def on_message(event):
            channel = next((name for name, entity in entities.items() if entity.id == event.message.peer_id.channel_id), None)
            if not channel:
                return
            if local and event.message.date < started_at:
                return
            payload = envelope(channel, event.message)
            try:
                spool.put(payload)
                if payload:
                    state["lastMessageReceivedAt"] = payload["receivedAt"]
                    log.info("received channel=%s message_id=%s receivedAt=%s", channel, event.id, payload["receivedAt"])
            except Exception as exc:
                log.error("local_spool_failed error=%s; stopping for history recovery", type(exc).__name__)
                await client.disconnect()

        async def publish():
            while True:
                row = spool.db.execute("SELECT id, payload FROM outbox ORDER BY rowid LIMIT 1").fetchone()
                if not row:
                    await asyncio.sleep(0.1)
                    continue
                try:
                    if local:
                        await asyncio.to_thread(local_post, "/ingest", json.loads(row[1]))
                    else:
                        await redis.xadd(STREAM, {"payload": row[1]})
                    spool.db.execute("DELETE FROM outbox WHERE id=?", (row[0],))
                    spool.db.commit()
                except Exception as exc:
                    log.error("backend_publish_failed error=%s; retained locally", type(exc).__name__)
                    await asyncio.sleep(2)

        async def heartbeat():
            while True:
                try:
                    connected = False
                    if client.is_connected():
                        await asyncio.wait_for(client(functions.updates.GetStateRequest()), timeout=5)
                        connected = True
                    await health(connected)
                except Exception as exc:
                    log.error("heartbeat_failed error=%s", type(exc).__name__)
                    with contextlib.suppress(Exception):
                        await health(False)
                await asyncio.sleep(3)

        async def recover():
            # Catch missed updates after reconnect; first start loads only 20 recent posts per channel.
            while True:
                try:
                    for channel, entity in entities.items():
                        previous = spool.cursor(channel)
                        highest = previous
                        async for message in client.iter_messages(entity, min_id=previous, limit=None if previous else 20):
                            spool.put(envelope(channel, message))
                            highest = max(highest, message.id)
                        spool.checkpoint(channel, highest)
                        state["sources"][channel] = True
                    await asyncio.sleep(60)
                except errors.FloodWaitError as exc:
                    log.warning("Telegram flood wait: %s seconds", exc.seconds)
                    await asyncio.sleep(exc.seconds + 1)
                except Exception as exc:
                    state["sources"][channel] = False
                    log.error("history_recovery_failed channel=%s error=%s", channel, type(exc).__name__)
                    await asyncio.sleep(10)

        tasks = [asyncio.create_task(fn()) for fn in ((publish, heartbeat) if local else (publish, heartbeat, recover))]
        tasks.append(asyncio.ensure_future(client.disconnected))
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
        raise RuntimeError("Telegram receiver stopped")
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if command == "run" and os.getenv("PROCESSING_BACKEND") != "postgres":
            with contextlib.suppress(Exception):
                await health(False)
        await client.disconnect()
        await redis.aclose()
        if spool:
            spool.db.close()
        if os.name != "nt":
            for path in session.parent.iterdir():
                if path.is_file():
                    path.chmod(0o600)

def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("telethon").setLevel(logging.WARNING)
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("login", "test-connection", "run"), default="run", nargs="?")
    args = parser.parse_args()
    try:
        api_id, api_hash, session = configuration()
        with exclusive_session(session):
            asyncio.run(run(args.command, api_id, api_hash, session))
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        detail = str(exc) if isinstance(exc, (ValueError, RuntimeError)) else type(exc).__name__
        log.error("TELEGRAM SOURCE OFFLINE: %s", detail)
        raise SystemExit(1)
