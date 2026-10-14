"""Conservative single-contract, next-bar-open MNQ strategy backtester.

For research only; never calls a broker. Missing bars are not gap-filled and
this cannot establish live execution viability. Historical MNQ data must be
sourced separately, with explicit roll and commission treatment.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from math import ceil, floor, isfinite
from typing import Callable, Sequence

from .core import Bar, Signal, StrategyConfig, generate_signal, MNQ_TICK_SIZE, MNQ_POINT_VALUE_USD


@dataclass(frozen=True)
class BacktestConfig:
    starting_equity_usd: float = 100_000.0
    commission_per_side_usd: float = 1.0
    slippage_ticks_per_side: int = 1
    quantity: int = 1
    warmup_bars: int = 210
    strategy_history_bars: int = 750

    def __post_init__(self):
        if (self.starting_equity_usd <= 0 or not isfinite(self.starting_equity_usd)
                or self.commission_per_side_usd < 0 or not isfinite(self.commission_per_side_usd)
                or self.slippage_ticks_per_side < 0 or self.quantity != 1
                or self.warmup_bars < 180 or self.strategy_history_bars < self.warmup_bars):
            raise ValueError("INVALID_BACKTEST_CONFIGURATION")


@dataclass(frozen=True)
class Trade:
    side: str
    entry_time: str
    exit_time: str
    entry_price: float
    exit_price: float
    net_pnl_usd: float
    exit_reason: str


def run_backtest(
    bars: Sequence[Bar],
    config: BacktestConfig = BacktestConfig(),
    strategy: StrategyConfig = StrategyConfig(),
    signal_fn: Callable[[Sequence[Bar], StrategyConfig], Signal] = generate_signal,
) -> dict:
    """Evaluate at completed close i-1, enter at next bar open i.

    Protective exit priority is STOP when a bar can hit both stop and target.
    A gap through a stop uses the *worse* open, never assumes a guaranteed stop
    fill. Results do not simulate market impact, margin or broker rejections.
    """
    if any(b.close_time >= c.close_time for b, c in zip(bars, bars[1:])):
        raise ValueError("NONMONOTONIC_HISTORY")
    # Exchange maintenance and weekend gaps are allowed, never filled.
    # Do not enter at a new-session open based on a pre-break signal.
    if not bars:
        raise ValueError("NO_HISTORICAL_BARS")
    equity = config.starting_equity_usd
    curve = [equity]
    peak = equity
    mdd = 0.0
    active = None
    trades: list[Trade] = []
    slip = config.slippage_ticks_per_side * MNQ_TICK_SIZE
    for i in range(1, len(bars)):
        bar = bars[i]
        if active is None and i >= config.warmup_bars and bar.close_time - bars[i-1].close_time == timedelta(minutes=5):
            # Completed bars strictly before this bar; never inspect bar i.
            preceding = bars[max(0, i - config.strategy_history_bars):i]
            signal = signal_fn(preceding, strategy)
            if signal.side in ("LONG", "SHORT") and signal.stop_distance_points and signal.target_distance_points:
                direction = 1 if signal.side == "LONG" else -1
                entry = bar.open + direction * slip
                stop_dist = ceil(signal.stop_distance_points / MNQ_TICK_SIZE) * MNQ_TICK_SIZE
                target_dist = floor(signal.target_distance_points / MNQ_TICK_SIZE) * MNQ_TICK_SIZE
                if target_dist > 0:
                    active = {
                        "side": signal.side, "direction": direction, "entry": entry,
                        "entry_time": bar.close_time.isoformat(),
                        "stop": entry - direction * stop_dist,
                        "target": entry + direction * target_dist,
                    }
        if active is not None:
            pos = active
            direction = pos["direction"]
            if direction == 1:
                stop_hit = bar.low <= pos["stop"]
                target_hit = bar.high >= pos["target"]
            else:
                stop_hit = bar.high >= pos["stop"]
                target_hit = bar.low <= pos["target"]
            if stop_hit:
                # Never improve a stop over the gap open.
                exit_reference = min(bar.open, pos["stop"]) if direction == 1 else max(bar.open, pos["stop"])
                reason = "STOP_FIRST_OR_GAP"
            elif target_hit:
                exit_reference = pos["target"]
                reason = "TARGET"
            elif i == len(bars) - 1:
                exit_reference = bar.close
                reason = "END_OF_DATA"
            else:
                exit_reference = None
            if exit_reference is not None:
                exit_price = exit_reference - direction * slip
                pnl = (exit_price - pos["entry"]) * direction * MNQ_POINT_VALUE_USD * config.quantity
                pnl -= 2 * config.commission_per_side_usd * config.quantity
                equity += pnl
                trades.append(Trade(pos["side"], pos["entry_time"], bar.close_time.isoformat(),
                                    pos["entry"], exit_price, pnl, reason))
                active = None
        # Closed-equity MDD, *not* a substitute for intrabar margin/risk stress.
        curve.append(equity)
        peak = max(peak, equity)
        mdd = max(mdd, 1 - equity / peak)
    profits = sum(t.net_pnl_usd for t in trades if t.net_pnl_usd > 0)
    losses = -sum(t.net_pnl_usd for t in trades if t.net_pnl_usd < 0)
    return {
        "starting_equity_usd": config.starting_equity_usd,
        "ending_equity_usd": equity,
        "net_pnl_usd": equity - config.starting_equity_usd,
        "return_fraction": equity / config.starting_equity_usd - 1,
        "max_closed_equity_drawdown_fraction": mdd,
        "trade_count": len(trades),
        "win_rate": (sum(t.net_pnl_usd > 0 for t in trades) / len(trades)) if trades else None,
        "profit_factor": (profits / losses) if losses else None,
        "trades": [t.__dict__ for t in trades],
        "model_limitations": [
            "CLOSED_EQUITY_MDD_EXCLUDES_INTRABAR_DRAWDOWN",
            "SINGLE_CONTRACT_FIXED_SIZE",
            "NO_BROKER_MARGIN_REJECTION_OR_PARTIAL_FILL_MODEL",
            "REQUIRES_REAL_MNQ_HISTORY_AND_OUT_OF_SAMPLE_VALIDATION",
        ],
    }
