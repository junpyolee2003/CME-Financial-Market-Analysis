"""PostgreSQL-only durable transport. Existing local and Redis paths stay unchanged."""
import asyncio
import contextlib
import json
import logging
import os
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
from telethon import events, functions, errors

log = logging.getLogger("telegram_postgres")
SOURCES = ("WalterBloomberg", "FinancialJuice")

def connection_url():
    value = os.environ.get("DATABASE_URL")
    if not value:
        raise ValueError("DATABASE_URL is required for postgres ingestion")
    parsed = urlsplit(value)
    return urlunsplit(parsed._replace(query=urlencode([(k,v) for k,v in parse_qsl(parsed.query) if k != "schema"])))

class PostgresTransport:
    def __init__(self, connection):
        self.connection = connection
        self.lock = asyncio.Lock()

    @classmethod
    async def connect(cls):
        import psycopg
        connection = await psycopg.AsyncConnection.connect(connection_url(), autocommit=True, connect_timeout=10)
        try:
            await connection.execute("SET statement_timeout = '15s'")
            cursor = await connection.execute("SELECT pg_try_advisory_lock(721041)")
            if not (await cursor.fetchone())[0]:
                raise RuntimeError("Another production Telegram receiver holds the database lease")
            return cls(connection)
        except BaseException:
            await connection.close()
            raise

    async def checkpoint(self, source, processed=False):
        column = 'lastProcessedMessageId' if processed else 'lastEnqueuedMessageId'
        async with self.lock:
            cursor = await self.connection.execute(f'SELECT "{column}" FROM "TelegramCheckpoint" WHERE "sourceId"=%s', (source,))
            row = await cursor.fetchone()
            return int(row[0]) if row else 0

    async def enqueue(self, payload):
        source, message_id = payload['channelName'], payload['telegramMessageId']
        if source not in SOURCES or not isinstance(message_id, int) or message_id <= 0:
            raise ValueError("Invalid Telegram identity")
        async with self.lock:
            async with self.connection.transaction():
                await self.connection.execute('''INSERT INTO "TelegramInbox" (id,"sourceId","messageId",payload)
                    VALUES (%s,%s,%s,%s::jsonb) ON CONFLICT ("sourceId","messageId") DO NOTHING''',
                    (f'{source}-{message_id}', source, message_id, json.dumps(payload)))
                await self.connection.execute('''INSERT INTO "TelegramCheckpoint" ("sourceId","lastEnqueuedMessageId") VALUES (%s,%s)
                    ON CONFLICT ("sourceId") DO UPDATE SET "lastEnqueuedMessageId"=GREATEST("TelegramCheckpoint"."lastEnqueuedMessageId",EXCLUDED."lastEnqueuedMessageId"),"updatedAt"=now()''', (source,message_id))

    async def heartbeat(self, state):
        async with self.lock:
            await self.connection.execute('''INSERT INTO "WorkerHealth" (name,payload) VALUES ('telegram',%s::jsonb)
                ON CONFLICT(name) DO UPDATE SET payload=EXCLUDED.payload,"updatedAt"=now()''', (json.dumps(state),))

    async def close(self):
        await self.connection.close()

async def backfill_channel(client, entity, source, transport, normalize, received, *, startup=False, initial_limit=20):
    checkpoint = await transport.checkpoint(source, processed=startup)
    if checkpoint:
        messages = client.iter_messages(entity, min_id=checkpoint, reverse=True)
    else:
        # Explicit initial window. Subsequent restarts recover ALL posts after checkpoint.
        recent = await client.get_messages(entity, limit=initial_limit)
        async def ordered():
            for item in sorted(recent, key=lambda m:m.id):
                yield item
        messages = ordered()
    count = 0
    async for message in messages:
        payload = normalize(source, message)
        if not payload:
            continue
        received_at = received.pop((source,message.id), None)
        if received_at:
            payload['receivedAt'] = received_at
        await transport.enqueue(payload)
        count += 1
    return count

async def run_postgres(client, entities):
    from .worker import envelope, utcnow
    transport = await PostgresTransport.connect()
    wake = asyncio.Event()
    received = {}
    state = {'connected':False,'sources':{name:False for name in SOURCES},'lastMessageReceivedAt':None}
    tasks = []
    initial_limit = int(os.environ.get('TELEGRAM_INITIAL_BACKFILL', '20'))
    if not 1 <= initial_limit <= 1000:
        await transport.close()
        raise ValueError('TELEGRAM_INITIAL_BACKFILL must be between 1 and 1000')

    async def on_message(event):
        channel = next((name for name, entity in entities.items() if entity.id == event.message.peer_id.channel_id),None)
        if channel and (event.message.raw_text or '').strip():
            now = utcnow()
            received[(channel,event.id)] = now
            # History is authoritative if this bounded timestamp cache is exhausted.
            if len(received)>10000:
                received.pop(next(iter(received)))
            state['lastMessageReceivedAt'] = now
            log.info('received source=%s messageId=%s receivedAt=%s',channel,event.id,now)
            wake.set()

    async def heartbeat():
        while True:
            connected = False
            try:
                if client.is_connected():
                    await asyncio.wait_for(client(functions.updates.GetStateRequest()),5)
                    connected = True
            except Exception as exc:
                log.error('mtproto_heartbeat_failed error=%s',type(exc).__name__)
            state['connected'] = connected
            await transport.heartbeat(state)
            await asyncio.sleep(3)

    async def synchronize():
        # Listener buffers wakeups during startup history; processing stays chronological.
        for source, entity in entities.items():
            count = await backfill_channel(client,entity,source,transport,envelope,received,startup=True,initial_limit=initial_limit)
            state['sources'][source] = True
            log.info('startup_backfill source=%s queued=%s',source,count)
        # Immediate second pass closes the startup/listener race, then every message wakes it.
        while True:
            wake.clear()
            for source, entity in entities.items():
                try:
                    await backfill_channel(client,entity,source,transport,envelope,received,initial_limit=initial_limit)
                    state['sources'][source] = True
                except errors.FloodWaitError as exc:
                    state['sources'][source] = False
                    log.warning('Telegram FloodWait source=%s seconds=%s',source,exc.seconds)
                    await asyncio.sleep(exc.seconds+1)
                    wake.set()
            try:
                await asyncio.wait_for(wake.wait(),timeout=30)
            except asyncio.TimeoutError:
                pass
    client.add_event_handler(on_message,events.NewMessage(chats=list(entities.values())))
    try:
        tasks = [asyncio.create_task(heartbeat()),asyncio.create_task(synchronize()),asyncio.ensure_future(client.disconnected)]
        done,_ = await asyncio.wait(tasks,return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
        raise RuntimeError('Production Telegram receiver stopped; restart required')
    finally:
        client.remove_event_handler(on_message)
        for task in tasks:task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
        state['connected'] = False
        with contextlib.suppress(Exception):await transport.heartbeat(state)
        await transport.close()
