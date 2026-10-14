"""Next-open, one-contract research backtest with marked equity and conservative exits."""
from dataclasses import dataclass
from datetime import timedelta
from math import ceil, floor, isfinite
from typing import Callable, Sequence
from .core import Bar, Signal, StrategyConfig, generate_signal, MNQ_TICK_SIZE, MNQ_POINT_VALUE_USD
from .data import session_id

@dataclass(frozen=True)
class BacktestConfig:
    starting_equity_usd: float = 100_000.0
    commission_per_side_usd: float = 1.0
    slippage_ticks_per_side: int = 1
    quantity: int = 1
    warmup_bars: int = 210
    strategy_history_bars: int = 750
    def __post_init__(self):
        if (not isfinite(self.starting_equity_usd) or self.starting_equity_usd <= 0
                or not isfinite(self.commission_per_side_usd) or self.commission_per_side_usd < 0
                or type(self.slippage_ticks_per_side) is not int or self.slippage_ticks_per_side < 0
                or type(self.quantity) is not int or self.quantity != 1
                or self.warmup_bars < 180 or self.strategy_history_bars < self.warmup_bars):
            raise ValueError('INVALID_BACKTEST_CONFIGURATION')

@dataclass(frozen=True)
class Trade:
    side: str
    entry_time: str
    exit_time: str
    entry_price: float
    exit_price: float
    net_pnl_usd: float
    exit_reason: str

def run_backtest(bars: Sequence[Bar], config: BacktestConfig = BacktestConfig(),
                 strategy: StrategyConfig = StrategyConfig(),
                 signal_fn: Callable = generate_signal, evaluation_start: int | None = None) -> dict:
    if not bars:
        raise ValueError('NO_HISTORICAL_BARS')
    if any(b.close_time >= c.close_time for b,c in zip(bars,bars[1:])):
        raise ValueError('NONMONOTONIC_HISTORY')
    cash = peak = closed_peak = config.starting_equity_usd
    mdd = closed_mdd = 0.0
    active = None
    trades = []
    curve = []
    slip = config.slippage_ticks_per_side * MNQ_TICK_SIZE
    daily = {}
    consecutive = max_consecutive = 0
    begin = max(config.warmup_bars, evaluation_start or 0)
    for i in range(1, len(bars)):
        bar = bars[i]
        if active is None and i >= begin and bar.close_time-bars[i-1].close_time == timedelta(minutes=5):
            signal = signal_fn(bars[max(0,i-config.strategy_history_bars):i], strategy)
            distances = (signal.stop_distance_points, signal.target_distance_points)
            if (signal.side in ('LONG','SHORT') and signal.as_of == bars[i-1].close_time
                    and all(x is not None and isfinite(x) and x > 0 for x in distances)):
                direction = 1 if signal.side == 'LONG' else -1
                entry = bar.open + direction * slip
                stop = ceil(distances[0]/MNQ_TICK_SIZE)*MNQ_TICK_SIZE
                target = floor(distances[1]/MNQ_TICK_SIZE)*MNQ_TICK_SIZE
                if target > 0:
                    active = {'side':signal.side,'direction':direction,'entry':entry,
                              'entry_time':(bar.close_time-timedelta(minutes=5)).isoformat(),
                              'stop':entry-direction*stop,'target':entry+direction*target}
                    cash -= config.commission_per_side_usd
        if active is not None:
            pos, direction = active, active['direction']
            stop_hit = bar.low <= pos['stop'] if direction == 1 else bar.high >= pos['stop']
            target_hit = bar.high >= pos['target'] if direction == 1 else bar.low <= pos['target']
            if stop_hit:
                reference = min(bar.open,pos['stop']) if direction == 1 else max(bar.open,pos['stop'])
                reason = 'STOP_FIRST_OR_GAP'
            elif target_hit:
                reference, reason = pos['target'], 'TARGET'
            elif i == len(bars)-1:
                reference, reason = bar.close, 'END_OF_DATA'
            else:
                reference = None
            if reference is not None:
                price = reference-direction*slip
                gross = (price-pos['entry'])*direction*MNQ_POINT_VALUE_USD
                cash += gross-config.commission_per_side_usd
                pnl = gross-2*config.commission_per_side_usd
                trades.append(Trade(pos['side'],pos['entry_time'],bar.close_time.isoformat(),pos['entry'],price,pnl,reason))
                consecutive = consecutive+1 if pnl < 0 else 0
                max_consecutive = max(max_consecutive,consecutive)
                active = None
        unrealized = (bar.close-active['entry'])*active['direction']*MNQ_POINT_VALUE_USD if active else 0.0
        marked = cash+unrealized
        peak, closed_peak = max(peak,marked), max(closed_peak,cash)
        mdd, closed_mdd = max(mdd,1-marked/peak), max(closed_mdd,1-cash/closed_peak)
        previous = curve[-1]['equity_usd'] if curve else config.starting_equity_usd
        day = session_id(bar.close_time)
        daily[day] = daily.get(day,0.0)+(marked-previous)
        curve.append({'at_utc':bar.close_time.isoformat(),'equity_usd':marked,'cash_usd':cash,'unrealized_pnl_usd':unrealized})
    wins = [t.net_pnl_usd for t in trades if t.net_pnl_usd>0]
    losses = [-t.net_pnl_usd for t in trades if t.net_pnl_usd<0]
    weekly = {}
    for t in trades:
        from datetime import datetime
        week = datetime.fromisoformat(t.entry_time).isocalendar()[:2]
        key = f'{week[0]}-W{week[1]:02d}'
        weekly[key] = weekly.get(key,0)+1
    return {'starting_equity_usd':config.starting_equity_usd,'ending_equity_usd':cash,
            'net_pnl_usd':cash-config.starting_equity_usd,'return_fraction':cash/config.starting_equity_usd-1,
            'max_drawdown_fraction':mdd,'max_closed_equity_drawdown_fraction':closed_mdd,
            'trade_count':len(trades),'win_rate':len(wins)/len(trades) if trades else None,
            'profit_factor':sum(wins)/sum(losses) if losses else None,
            'average_win_loss_ratio':(sum(wins)/len(wins))/(sum(losses)/len(losses)) if wins and losses else None,
            'expectancy_usd':sum(t.net_pnl_usd for t in trades)/len(trades) if trades else None,
            'max_consecutive_losses':max_consecutive,'max_daily_loss_usd':max(0,-min(daily.values(),default=0)),
            'weekly_round_trips':weekly,'equity_curve':curve,'trades':[t.__dict__ for t in trades],
            'model_limitations':['CLOSE_MARKED_MDD_NOT_TICK_LEVEL_INTRABAR_MDD','SINGLE_CONTRACT_FIXED_SIZE',
                'NO_BROKER_MARGIN_REJECTION_OR_PARTIAL_FILL_MODEL','COMMISSION_ASSUMPTION_NOT_OFFICIAL_RATE',
                'WEEKLY_ROUND_TRIPS_NOT_OFFICIAL_QUALIFYING_TRANSACTION_COUNT',
                'REQUIRES_REAL_MNQ_HISTORY_AND_OUT_OF_SAMPLE_VALIDATION']}
