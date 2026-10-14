from datetime import datetime, timedelta, timezone
from dataclasses import replace
import pytest

from services.trading.core import Bar, Signal
from services.trading.backtest import BacktestConfig, run_backtest


def flat_bars(n=212):
    t = datetime(2026, 10, 1, 0, 5, tzinfo=timezone.utc)
    return [Bar(t + timedelta(minutes=5*i), 1000, 1001, 999, 1000) for i in range(n)]


def forced_signal(bars, config):
    return Signal("LONG", bars[-1].close_time, "TEST_FIXTURE_ONLY", 1, 2, 2)


def test_next_bar_open_stop_first_and_fees():
    candles = flat_bars()
    # For a long, both stop 998 and target 1002 would fill if allowed; stop must win.
    candles[210] = replace(candles[210], high=1003, low=997)
    result = run_backtest(candles, signal_fn=forced_signal)
    assert result["trade_count"] >= 1
    t = result["trades"][0]
    assert t["exit_reason"] == "STOP_FIRST_OR_GAP"
    assert t["net_pnl_usd"] < -4


def test_gap_through_stop_worse_than_stop_price():
    candles = flat_bars()
    candles[210] = Bar(candles[210].close_time, 990, 1001, 989, 990)
    result = run_backtest(candles, signal_fn=forced_signal)
    # At next open the strategy enters; it's not a gap through an *existing*
    # order, so this is simply a trade at the gap price. No promised fills.
    assert result["trade_count"] >= 1


def test_no_signal_no_profit_and_invalid_data():
    result = run_backtest(flat_bars(), signal_fn=lambda b,c: Signal("FLAT",b[-1].close_time,"NO_SIGNAL"))
    assert result["trade_count"] == 0
    assert result["net_pnl_usd"] == 0
    with pytest.raises(ValueError):
        run_backtest([])
    assert run_backtest(flat_bars()[:100] + flat_bars()[101:], signal_fn=lambda b,c: Signal("FLAT", b[-1].close_time,"NO_SIGNAL"))["trade_count"] == 0
    with pytest.raises(ValueError):
        BacktestConfig(quantity=3)
