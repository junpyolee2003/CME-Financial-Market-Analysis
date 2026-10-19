"""Protection prices from the immutable entry plan, never the active model.

Arithmetic helper only. The live manager must supply independently confirmed
broker fills, reconcile orders/positions and use the existing signed SDK gate.
An order acknowledgement or an AI signal is not a confirmed fill.
"""
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from math import isfinite
from .ls_broker_command_journal import BrokerCommandJournal, JournalBlocked


def levels_for_confirmed_fill(journal: BrokerCommandJournal, command_id, *,
                             confirmed_fill_price, broker_fill_confirmed=False):
    if broker_fill_confirmed is not True:
        raise JournalBlocked('BROKER_CONFIRMED_FILL_REQUIRED')
    if type(confirmed_fill_price) not in (int,float) or not isfinite(confirmed_fill_price) or confirmed_fill_price<=0:
        raise JournalBlocked('INVALID_BROKER_FILL_PRICE')
    plan=journal.entry_risk(command_id)
    price=Decimal(str(confirmed_fill_price));tick=Decimal('0.25')
    if price%tick:
        raise JournalBlocked('BROKER_FILL_OFF_TICK')
    stop=Decimal(str(plan['stop_points']));target=Decimal(str(plan['target_points']))
    # Round each exit toward the entry: never increase original risk merely
    # to make a model's fractional-point distances fit an exchange tick.
    if plan['side']=='BUY':
        stop_price=((price-stop)/tick).to_integral_value(rounding=ROUND_CEILING)*tick
        target_price=((price+target)/tick).to_integral_value(rounding=ROUND_FLOOR)*tick
        side='SELL'
    else:
        stop_price=((price+stop)/tick).to_integral_value(rounding=ROUND_FLOOR)*tick
        target_price=((price-target)/tick).to_integral_value(rounding=ROUND_CEILING)*tick
        side='BUY'
    if min(stop_price,target_price)<=0 or stop_price==price or target_price==price:
        raise JournalBlocked('PROTECTION_DISTANCE_SMALLER_THAN_TICK')
    return dict(command_id=command_id,contract=plan['contract'],exit_side=side,
        quantity=plan['quantity'],stop_price=float(stop_price),target_price=float(target_price),
        horizon_minutes=plan['horizon_minutes'],model_release_id=plan['model_release_id'],
        model_release_hash=plan['model_release_hash'],transport_attempted=False)
