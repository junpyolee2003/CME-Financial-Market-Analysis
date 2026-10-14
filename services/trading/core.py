"""Deterministic, broker-independent MNQ signal and risk checks.

These functions are deliberately *not* an execution interface. They require a
real CME contract identity and completed bars. Any missing eligibility input
blocks an order rather than silently falling back to a proxy price.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from math import isfinite
from typing import Literal, Sequence

Side = Literal["LONG", "SHORT", "FLAT"]
MNQ_POINT_VALUE_USD = 2.0
MNQ_TICK_SIZE = 0.25


@dataclass(frozen=True)
class Bar:
    """OHLC for a **completed** 5-minute bar, indexed by bar close UTC."""
    close_time: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0

    def __post_init__(self) -> None:
        if self.close_time.tzinfo is None or self.close_time.utcoffset() is None:
            raise ValueError("BAR_TIME_MUST_BE_TIMEZONE_AWARE")
        prices = (self.open, self.high, self.low, self.close)
        if not all(isfinite(float(p)) and float(p) > 0 for p in prices):
            raise ValueError("INVALID_BAR_PRICE")
        if self.low > min(self.open, self.close) or self.high < max(self.open, self.close) or self.low > self.high:
            raise ValueError("INCONSISTENT_OHLC")
        if not isfinite(self.volume) or self.volume < 0:
            raise ValueError("INVALID_VOLUME")


@dataclass(frozen=True)
class StrategyConfig:
    fast_ema: int = 20
    slow_ema: int = 60
    breakout_bars: int = 20
    atr_bars: int = 14
    stop_atr: float = 1.5
    target_atr: float = 3.0


@dataclass(frozen=True)
class Signal:
    side: Side
    as_of: datetime | None
    reason: str
    atr_points: float | None = None
    stop_distance_points: float | None = None
    target_distance_points: float | None = None


def _ema(values: Sequence[float], period: int) -> float:
    if len(values) < period or period < 1:
        raise ValueError("EMA_INSUFFICIENT_BARS")
    e = sum(values[:period]) / period
    alpha = 2.0 / (period + 1)
    for value in values[period:]:
        e = alpha * value + (1 - alpha) * e
    return e


def _atr(bars: Sequence[Bar], period: int) -> float:
    if period < 1 or len(bars) <= period:
        raise ValueError("ATR_INSUFFICIENT_BARS")
    tr = [max(bars[i].high - bars[i].low,
              abs(bars[i].high - bars[i - 1].close),
              abs(bars[i].low - bars[i - 1].close))
          for i in range(len(bars) - period, len(bars))]
    return sum(tr) / period


def _completed_15m(bars: Sequence[Bar]) -> list[float]:
    """Require three consecutive 5m closes aligned to each 15m boundary.

    A missing 5m bar invalidates that 15m bucket. An unfinished 15m bucket
    cannot influence the filter; no OHLC interpolation is performed.
    """
    buckets: dict[datetime, list[Bar]] = {}
    for bar in bars:
        t = bar.close_time.astimezone(timezone.utc)
        if t.second or t.microsecond or t.minute % 5:
            raise ValueError("FIVE_MINUTE_CLOSE_TIME_REQUIRED")
        seconds = int(t.timestamp())
        end = datetime.fromtimestamp(((seconds + 899) // 900) * 900, tz=timezone.utc)
        buckets.setdefault(end, []).append(bar)
    result = []
    for end in sorted(buckets):
        group = buckets[end]
        expected = [end - timedelta(minutes=10), end - timedelta(minutes=5), end]
        if len(group) == 3 and [b.close_time.astimezone(timezone.utc) for b in group] == expected:
            result.append(group[-1].close)
    return result


def generate_signal(bars: Sequence[Bar], config: StrategyConfig = StrategyConfig()) -> Signal:
    """Return a V1 breakout candidate from completed 5m bars only.

    Signal generation is not a permission to trade. The execution gate must
    separately verify CME instrument identity, freshness and broker state.
    """
    if not bars:
        return Signal("FLAT", None, "NO_BARS")
    timestamp = bars[-1].close_time
    if any(left.close_time >= right.close_time for left, right in zip(bars, bars[1:])):
        return Signal("FLAT", timestamp, "UNSORTED_OR_DUPLICATED_BARS")
    # Old session breaks are permissible. Only the entry/ATR lookback must
    # be contiguous; never interpolate a missing recent five-minute candle.
    recent = bars[-max(config.breakout_bars + 1, config.atr_bars + 1):]
    if any(right.close_time - left.close_time != timedelta(minutes=5) for left, right in zip(recent, recent[1:])):
        return Signal("FLAT", timestamp, "INCOMPLETE_RECENT_FIVE_MINUTE_HISTORY")
    needed = max(config.breakout_bars + 1, config.atr_bars + 1, config.slow_ema * 3)
    if len(bars) < needed:
        return Signal("FLAT", timestamp, "INSUFFICIENT_HISTORY")
    try:
        ht = _completed_15m(bars)
        if len(ht) < config.slow_ema:
            return Signal("FLAT", timestamp, "INSUFFICIENT_COMPLETED_HTF_BARS")
        fast = _ema(ht, config.fast_ema)
        slow = _ema(ht, config.slow_ema)
        atr = _atr(bars, config.atr_bars)
    except ValueError as exc:
        return Signal("FLAT", timestamp, str(exc))
    if atr <= 0:
        return Signal("FLAT", timestamp, "ZERO_ATR")
    prior = bars[-1 - config.breakout_bars:-1]
    last = bars[-1]
    if fast > slow and last.close > max(b.high for b in prior):
        side: Side = "LONG"
    elif fast < slow and last.close < min(b.low for b in prior):
        side = "SHORT"
    else:
        return Signal("FLAT", timestamp, "NO_CONFIRMED_BREAKOUT", atr_points=atr)
    return Signal(side, timestamp, "CONFIRMED_5M_BREAKOUT_15M_TREND",
                  atr_points=atr, stop_distance_points=config.stop_atr * atr,
                  target_distance_points=config.target_atr * atr)


@dataclass(frozen=True)
class ExecutionContext:
    """Everything required to approve an order; booleans default to unsafe."""
    now: datetime
    quote_time: datetime | None
    source_role: str
    actual_contract: bool
    contract_code: str
    account_equity_usd: float | None
    session_start_equity_usd: float | None
    realized_pnl_usd: float | None
    unrealized_pnl_usd: float | None
    open_positions: int | None
    pending_orders: int | None
    broker_authenticated: bool = False
    broker_positions_reconciled: bool = False
    account_is_simulation: bool = False
    user_enabled_trading: bool = False
    emergency_stop: bool = True
    latest_broker_error: bool = True


@dataclass(frozen=True)
class RiskPolicy:
    max_contracts: int = 1
    max_risk_per_trade_fraction: float = 0.0025
    max_daily_loss_fraction: float = 0.01
    max_quote_age_seconds: int = 90
    max_signal_age_seconds: int = 360
    commission_per_side_usd: float = 1.0
    slippage_ticks_per_side: int = 1

    def __post_init__(self):
        if (type(self.max_contracts) is not int or self.max_contracts != 1
                or not 0 < self.max_risk_per_trade_fraction <= 0.0025
                or not 0 < self.max_daily_loss_fraction <= 0.01
                or not 0 < self.max_quote_age_seconds <= 90
                or not 0 < self.max_signal_age_seconds <= 360
                or not isfinite(self.commission_per_side_usd) or self.commission_per_side_usd < 0
                or type(self.slippage_ticks_per_side) is not int or self.slippage_ticks_per_side < 0):
            raise ValueError("RISK_POLICY_EXCEEDS_IMMUTABLE_LIMITS")


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reasons: tuple[str, ...]
    contracts: int = 0
    max_loss_at_stop_usd: float = 0.0


def evaluate_entry(signal: Signal, ctx: ExecutionContext, policy: RiskPolicy = RiskPolicy()) -> Decision:
    """Fail-closed gate; broker buying power, trading hours and tick rounding
    still need broker confirmation before placing a real simulated order.
    """
    reasons: list[str] = []
    if ctx.now.tzinfo is None or ctx.now.utcoffset() is None:
        reasons.append("NOW_TIMEZONE_REQUIRED")
    if signal.side not in ("LONG", "SHORT") or signal.as_of is None:
        reasons.append("NO_ENTRY_SIGNAL")
    if ctx.source_role != "ACTUAL_CME_CONTRACT_REALTIME" or not ctx.actual_contract:
        reasons.append("ACTUAL_CME_FEED_REQUIRED")
    import re
    if not re.fullmatch(r"MNQ[FGHJKMNQUVXZ][0-9]{2}", ctx.contract_code):
        reasons.append("MNQ_CONTRACT_REQUIRED")
    if ctx.quote_time is None or ctx.quote_time.tzinfo is None:
        reasons.append("QUOTE_TIMESTAMP_REQUIRED")
    elif ctx.now.tzinfo is not None:
        age = (ctx.now - ctx.quote_time).total_seconds()
        if age < -2 or age > policy.max_quote_age_seconds:
            reasons.append("STALE_OR_FUTURE_QUOTE")
    if signal.as_of is not None and (signal.as_of.tzinfo is None or signal.as_of.utcoffset() is None):
        reasons.append("SIGNAL_TIMESTAMP_REQUIRED")
    elif signal.as_of is not None and ctx.now.tzinfo is not None:
        age = (ctx.now - signal.as_of).total_seconds()
        if age < 0 or age > policy.max_signal_age_seconds:
            reasons.append("STALE_OR_FUTURE_SIGNAL")
    if not ctx.account_is_simulation:
        reasons.append("SIMULATION_ONLY")
    if not ctx.broker_authenticated:
        reasons.append("BROKER_NOT_AUTHENTICATED")
    if not ctx.broker_positions_reconciled:
        reasons.append("POSITIONS_NOT_RECONCILED")
    if ctx.emergency_stop or not ctx.user_enabled_trading:
        reasons.append("TRADING_DISABLED")
    if ctx.latest_broker_error:
        reasons.append("BROKER_ERROR_UNRESOLVED")
    if ctx.open_positions != 0 or ctx.pending_orders != 0:
        reasons.append("POSITION_OR_ORDER_ALREADY_EXISTS")
    money = (ctx.account_equity_usd, ctx.session_start_equity_usd,
             ctx.realized_pnl_usd, ctx.unrealized_pnl_usd)
    if any(x is None or not isfinite(float(x)) for x in money):
        reasons.append("ACCOUNT_PNL_NOT_VERIFIED")
    elif ctx.account_equity_usd <= 0 or ctx.session_start_equity_usd <= 0:
        reasons.append("INVALID_ACCOUNT_EQUITY")
    elif ctx.realized_pnl_usd + ctx.unrealized_pnl_usd <= -ctx.session_start_equity_usd * policy.max_daily_loss_fraction:
        reasons.append("DAILY_LOSS_LIMIT_REACHED")
    stop = signal.stop_distance_points
    target = signal.target_distance_points
    if stop is None or target is None or not isfinite(stop) or not isfinite(target) or stop <= 0 or target <= 0:
        reasons.append("INVALID_STOP_TARGET")
    if policy.max_contracts < 1 or policy.max_risk_per_trade_fraction <= 0 or policy.max_daily_loss_fraction <= 0:
        reasons.append("INVALID_RISK_POLICY")
    if reasons:
        return Decision(False, tuple(dict.fromkeys(reasons)))
    # Conservative tick rounding for *loss*; fees/slippage are additional costs.
    from math import ceil, floor
    stop_ticks = ceil(stop / MNQ_TICK_SIZE)
    loss_per_contract = (stop_ticks * MNQ_TICK_SIZE * MNQ_POINT_VALUE_USD
                         + 2 * policy.commission_per_side_usd
                         + 2 * policy.slippage_ticks_per_side * MNQ_TICK_SIZE * MNQ_POINT_VALUE_USD)
    available = ctx.account_equity_usd * policy.max_risk_per_trade_fraction
    remaining_daily = (ctx.session_start_equity_usd * policy.max_daily_loss_fraction
                       + ctx.realized_pnl_usd + ctx.unrealized_pnl_usd)
    quantity = min(policy.max_contracts, floor(min(available, remaining_daily) / loss_per_contract))
    if quantity < 1:
        return Decision(False, ("RISK_BUDGET_INSUFFICIENT",))
    return Decision(True, (), quantity, quantity * loss_per_contract)

