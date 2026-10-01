import unittest
from types import SimpleNamespace
from datetime import datetime, timezone
from ingestion.recovery import backfill_channel
from ingestion.worker import envelope

class Transport:
    def __init__(self, processed=0, enqueued=0, fail=None):
        self.processed=processed
        self.enqueued=enqueued
        self.ids=[]
        self.fail=fail
    async def checkpoint(self, source, processed=False):
        return self.processed if processed else self.enqueued
    async def enqueue(self, payload):
        value=payload['telegramMessageId']
        if value==self.fail:raise RuntimeError('database unavailable')
        self.ids.append(value)
        self.enqueued=max(self.enqueued,value)

class LocalProcessedTransport(Transport):
    async def enqueue(self, payload):
        value=payload['telegramMessageId']
        if value not in self.ids:
            self.ids.append(value)
        self.processed=max(self.processed,value)
        self.enqueued=max(self.enqueued,value)

class Client:
    def __init__(self, ids):
        self.messages=[SimpleNamespace(id=i,raw_text='unit test fixture',date=datetime.now(timezone.utc)) for i in ids]
        self.last_min=None
    async def get_messages(self, entity, limit):
        return sorted(self.messages,key=lambda m:m.id,reverse=True)[:limit]
    async def iter_messages(self, entity, min_id, reverse):
        self.last_min=min_id
        assert reverse is True
        for message in sorted(self.messages,key=lambda m:m.id):
            if message.id>min_id:yield message

class BackfillTests(unittest.IsolatedAsyncioTestCase):
    async def test_restart_replays_since_processed_not_enqueued(self):
        client=Client([12,10,11]);transport=Transport(processed=10,enqueued=12)
        await backfill_channel(client,None,'WalterBloomberg',transport,envelope,{},startup=True)
        self.assertEqual(transport.ids,[11,12])
        self.assertEqual(client.last_min,10)
    async def test_initial_window_is_bounded_and_chronological(self):
        transport=Transport()
        await backfill_channel(Client([1,5,3,4,2]),None,'FinancialJuice',transport,envelope,{},startup=True,initial_limit=3)
        self.assertEqual(transport.ids,[3,4,5])
    async def test_db_failure_does_not_advance_past_unstored_message(self):
        transport=Transport(processed=10,enqueued=10,fail=12)
        with self.assertRaises(RuntimeError):
            await backfill_channel(Client([11,12,13]),None,'FinancialJuice',transport,envelope,{},startup=True)
        self.assertEqual(transport.enqueued,11)
        self.assertEqual(transport.ids,[11])
    async def test_second_pass_catches_message_that_arrived_during_startup(self):
        client=Client([10]);transport=Transport()
        await backfill_channel(client,None,'WalterBloomberg',transport,envelope,{},startup=True)
        client.messages.append(SimpleNamespace(id=11,raw_text='new test fixture',date=datetime.now(timezone.utc)))
        await backfill_channel(client,None,'WalterBloomberg',transport,envelope,{})
        self.assertEqual(transport.ids,[10,11])
    async def test_local_restart_processes_checkpoint_gap_exactly_once(self):
        client=Client([101,102,103]);transport=LocalProcessedTransport(processed=100,enqueued=100)
        await backfill_channel(client,None,'WalterBloomberg',transport,envelope,{},startup=True)
        await backfill_channel(client,None,'WalterBloomberg',transport,envelope,{},startup=True)
        self.assertEqual(transport.ids,[101,102,103])
        self.assertEqual(transport.processed,103)

if __name__=='__main__':unittest.main()
