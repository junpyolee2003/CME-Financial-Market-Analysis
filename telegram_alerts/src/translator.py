"""Optional one-line Korean summary, added to an alert by edit after the original was sent.

Off by default. Turns itself off when ANTHROPIC_API_KEY is missing. A slow or failed call
never delays or blocks the original alert: it only means no summary line.
"""
from __future__ import annotations

import logging

import anthropic

log = logging.getLogger(__name__)

SYSTEM = ("You turn one financial news post into a single concise Korean sentence for futures traders "
          "(WTI, natural gas, Nasdaq 100, gold, silver). Keep every number, ticker, unit and named source "
          "exactly as written. Do not add facts, opinions or predictions. Output only the Korean sentence.")


class Translator:
    def __init__(self, api_key: str, model: str, timeout_seconds: float = 8.0):
        self.model = model
        self.client = anthropic.AsyncAnthropic(api_key=api_key, timeout=timeout_seconds, max_retries=1)

    async def summarize(self, text: str) -> str | None:
        try:
            response = await self.client.messages.create(
                model=self.model, max_tokens=300, system=SYSTEM,
                messages=[{"role": "user", "content": text[:4000]}])
        except anthropic.RateLimitError:
            log.warning("translation rate limited")
            return None
        except anthropic.APIStatusError as exc:
            log.warning("translation API error %s", exc.status_code)
            return None
        except anthropic.APIConnectionError:
            log.warning("translation connection error")
            return None
        if response.stop_reason == "refusal":
            return None
        line = " ".join(b.text for b in response.content if b.type == "text").strip()
        return line.splitlines()[0].strip() if line else None

    async def close(self) -> None:
        await self.client.close()
