"""Token buckets for Bot API limits: ~20 messages/minute per group, ~30/second overall."""
from __future__ import annotations

import time
from typing import Callable


class TokenBucket:
    def __init__(self, capacity: float, per_second: float, clock: Callable[[], float] = time.monotonic):
        self.capacity = capacity
        self.rate = per_second
        self.clock = clock
        self.tokens = capacity
        self.updated = clock()

    def _refill(self) -> None:
        now = self.clock()
        self.tokens = min(self.capacity, self.tokens + (now - self.updated) * self.rate)
        self.updated = now

    def available(self) -> bool:
        self._refill()
        return self.tokens >= 1

    def take(self) -> None:
        self._refill()
        self.tokens -= 1  # may go negative when an URGENT alert overrides the limit


class RateLimiter:
    def __init__(self, per_chat_per_minute: int = 20, global_per_second: int = 30,
                 clock: Callable[[], float] = time.monotonic):
        self.per_chat_per_minute = per_chat_per_minute
        self.clock = clock
        self.global_bucket = TokenBucket(global_per_second, global_per_second, clock)
        self.chats: dict[int, TokenBucket] = {}

    def _chat(self, chat_id: int) -> TokenBucket:
        if chat_id not in self.chats:
            self.chats[chat_id] = TokenBucket(self.per_chat_per_minute, self.per_chat_per_minute / 60, self.clock)
        return self.chats[chat_id]

    def try_acquire(self, chat_id: int) -> bool:
        chat = self._chat(chat_id)
        if chat.available() and self.global_bucket.available():
            chat.take()
            self.global_bucket.take()
            return True
        return False

    def force(self, chat_id: int) -> None:
        """Spend a token even without budget (URGENT). Telegram's 429 retry_after is the backstop."""
        self._chat(chat_id).take()
        self.global_bucket.take()
