"""Shared chronological Telegram history recovery for local and PostgreSQL transports."""

from dataclasses import dataclass


@dataclass(frozen=True)
class BackfillResult:
    queued: int
    checkpoint_before: int
    last_processed_message_id: int
    latest_known_channel_message_id: int

    @property
    def missing_count(self):
        return max(0, self.latest_known_channel_message_id - self.last_processed_message_id)


async def backfill_channel(
    client,
    entity,
    source,
    transport,
    normalize,
    received,
    *,
    startup=False,
    initial_limit=20,
):
    """Queue every message after the durable checkpoint in chronological order.

    A bounded window is used only when a source has no checkpoint yet. Both local
    and production transports must make enqueue idempotent by source/message ID.
    """
    checkpoint = await transport.checkpoint(source, processed=startup)
    latest = await client.get_messages(entity, limit=1)
    latest_known = max((message.id for message in latest), default=checkpoint)
    if checkpoint:
        messages = client.iter_messages(entity, min_id=checkpoint, reverse=True)
    else:
        recent = await client.get_messages(entity, limit=initial_limit)

        async def ordered():
            for item in sorted(recent, key=lambda message: message.id):
                yield item

        messages = ordered()
        latest_known = max((message.id for message in recent), default=0)
    count = 0
    async for message in messages:
        payload = normalize(source, message)
        if not payload:
            continue
        received_at = received.pop((source, message.id), None)
        if received_at:
            payload["receivedAt"] = received_at
        await transport.enqueue(payload)
        count += 1
    processed = await transport.checkpoint(source, processed=True)
    return BackfillResult(count, checkpoint, processed, latest_known)
