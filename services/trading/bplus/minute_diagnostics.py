"""Fail-closed LS DEMO OVC one-minute diagnostics. Never certifies bars or sends orders."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from .integration.live_bars import decode_trade

def minute(t):
    return t.replace(second=0, microsecond=0)

class MinuteDiagnostics:
    def __init__(self, contract):
        self.contract = contract
        self.reset()

    def reset(self):
        self.connected_at = None
        self.previous = None
        self.candidates = {}
        self.seen = {}
        self.faults = set()
        self.last_received = None
        self.pre_bucket_cumulative = {}

    def connect(self, at):
        self.reset()
        if at.tzinfo is None:
            raise ValueError("UTC_CLOCK_REQUIRED")
        self.connected_at = at.astimezone(timezone.utc)

    def add(self, frame, received_at):
        if self.connected_at is None:
            return {"status": "REJECTED", "reason": "NOT_CONNECTED"}
        try:
            trade = decode_trade(frame, self.contract, received_at)
        except (ValueError, TypeError, KeyError):
            self.faults.add(minute(received_at.astimezone(timezone.utc)))
            return {"status": "REJECTED", "reason": "INVALID_TRADE"}
        start = minute(trade.event_at)
        if self.previous and (trade.event_at < self.previous.event_at or trade.received_at < self.previous.received_at):
            self.faults.add(start)
            return {"status": "REJECTED", "reason": "REVERSED_CLOCK"}
        if self.previous and (trade.received_at-self.previous.received_at).total_seconds()>20:
            edge=minute(self.previous.event_at)
            while edge<=start:
                self.faults.add(edge)
                edge+=timedelta(minutes=1)
        ident = trade.identity
        payload = (trade.event_at, trade.price, trade.size)
        if ident is None or trade.size is None:
            self.faults.add(start)
        elif ident in self.seen:
            if self.seen[ident] == payload:
                return {"status": "DUPLICATE"}
            self.faults.add(start)
            return {"status": "REJECTED", "reason": "CONFLICTING_IDENTITY"}
        if self.previous and trade.session != self.previous.session:
            self.faults.add(start)
        if self.previous and ident and self.previous.identity:
            if trade.cumulative-self.previous.cumulative != trade.size:
                self.faults.add(start)
                self.faults.add(minute(self.previous.event_at))
        if ident:
            self.seen[ident] = payload
        if start not in self.candidates and self.previous is not None:\n            self.pre_bucket_cumulative[start] = (self.previous.cumulative, self.previous.session)\n        self.candidates.setdefault(start, []).append(trade)
        self.previous = trade
        self.last_received = trade.received_at
        if len(self.seen)>100000:
            self.seen=dict(list(self.seen.items())[-50000:])
        return {"status": "ACCEPTED"}

    def candidate(self, end, now):
        """Uncertified candidate; needs independent contemporary provider chart and clock/roll checks."""
        if end.tzinfo is None or now.tzinfo is None:
            return {"status": "BLOCKED", "reason": "UTC_CLOCK_REQUIRED"}
        end=end.astimezone(timezone.utc)
        now=now.astimezone(timezone.utc)
        start=end-timedelta(minutes=1)
        def blocked(reason):
            return {"status": "BLOCKED", "reason": reason, "bar_close_time_utc": end.isoformat()}
        if not self.connected_at or self.connected_at>start:
            return blocked("PARTIAL_OR_DISCONNECTED")
        if end.second or end.microsecond or not 3<=(now-end).total_seconds()<=60:
            return blocked("NOT_MATURE")
        if start in self.faults:
            return blocked("STREAM_INCOMPLETE")
        if not self.previous or self.previous.event_at<end:
            return blocked("POST_CLOSE_WATERMARK_MISSING")
        if not self.last_received or (now-self.last_received).total_seconds()>20:
            return blocked("STALE_STREAM")
        trades=self.candidates.get(start,[])
        if not trades:
            return blocked("NO_TRADES")
        vals=[Decimal(str(t.price)) for t in trades]
        baseline, base_session = self.pre_bucket_cumulative.get(start, (None, None))\n        first, last = trades[0], trades[-1]\n        delta = (last.cumulative - baseline\n                 if baseline is not None and last.cumulative is not None\n                 and base_session == last.session and baseline <= last.cumulative else None)\n        return {"status": "UNCERTIFIED_CANDIDATE", "contract": self.contract,
                "start_at": start.isoformat(), "end_at": end.isoformat(),
                "open": float(vals[0]), "high": float(max(vals)),
                "low": float(min(vals)), "close": float(vals[-1]),
                "volume": sum(t.size for t in trades), "sum_trdq": sum(t.size for t in trades),\n                "totq_delta": delta, "baseline_totq": baseline,\n                "first_totq": first.cumulative, "last_totq": last.cumulative,\n                "first_trade_price": first.price, "last_trade_price": last.price,\n                "messages": len(trades),
                "provider_clock_verified": False, "roll_verified": False,
                "execution_permitted": False}
