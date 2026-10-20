"""Private SDK snapshot -> broker-attested sizing counts.

Only counts positions and open orders from an already independently verified
same-account SDK snapshot. The balance TR's EvalAssetAmt is NOT orderable funds.
No networking, secrets, journal modifications or order transmission.
"""
from collections.abc import Mapping
from decimal import Decimal
from .dynamic_sizing import BrokerSizingFacts, SizingBlocked, money

def _integer(value,name):
    n=money(value,name)
    if n!=n.to_integral_value():
        raise SizingBlocked(name+'_NOT_INTEGER')
    return int(n)

def sizing_facts_from_verified_snapshot(snapshot:Mapping, *,
    available_funds_usd,initial_margin_per_contract_usd,
    funds_verified:bool,margin_verified:bool,expected_contract:str):
    if not isinstance(snapshot,Mapping) or snapshot.get('verified') is not True:
        raise SizingBlocked('VERIFIED_BROKER_SNAPSHOT_REQUIRED')
    if snapshot.get('contract') not in (None,expected_contract):
        raise SizingBlocked('BROKER_CONTRACT_MISMATCH')
    if funds_verified is not True or margin_verified is not True:
        raise SizingBlocked('ORDERABLE_FUNDS_AND_MARGIN_ATTESTATION_REQUIRED')
    rows=snapshot.get('rows')
    if not isinstance(rows,Mapping):
        raise SizingBlocked('BROKER_ROWS_REQUIRED')
    positions=rows.get('CIDBQ01500')
    orders=rows.get('CIDBQ01800')
    if not isinstance(positions,list) or not isinstance(orders,list):
        raise SizingBlocked('COMPLETE_POSITION_AND_ORDER_ROWS_REQUIRED')
    existing=0
    for p in positions:
        if not isinstance(p,Mapping) or p.get('IsuCodeVal')!=expected_contract:
            raise SizingBlocked('POSITION_CONTRACT_UNVERIFIED')
        existing+=_integer(p.get('BalQty'),'POSITION_BALANCE')
    pending=0
    seen=set()
    for o in orders:
        if not isinstance(o,Mapping) or o.get('IsuCodeVal')!=expected_contract:
            raise SizingBlocked('ORDER_CONTRACT_UNVERIFIED')
        oid=(str(o.get('OrdDt','')),str(o.get('OvrsFutsOrdNo','')))
        if not all(oid) or oid in seen:
            raise SizingBlocked('ORDER_IDENTITY_UNVERIFIED_OR_DUPLICATE')
        seen.add(oid)
        total=_integer(o.get('OrdQty'),'ORDER_TOTAL')
        filled=_integer(o.get('ExecQty'),'ORDER_FILLED')
        canceled=_integer(o.get('CancQty'),'ORDER_CANCELED')
        rejected=_integer(o.get('RjtQty'),'ORDER_REJECTED')
        remainder=total-filled-canceled-rejected
        if remainder<0:
            raise SizingBlocked('ORDER_REMAINING_NEGATIVE')
        # Without authoritative open/close classification, conservatively
        # reserve any outstanding contract as an entry exposure.
        pending+=remainder
    return BrokerSizingFacts(
        available_funds_usd=money(available_funds_usd,'AVAILABLE_FUNDS'),
        initial_margin_per_contract_usd=money(initial_margin_per_contract_usd,'MARGIN'),
        existing_position_contracts=existing,
        pending_entry_contracts=pending,
        account_verified=True,margin_verified=True,
        positions_verified=True,orders_verified=True)
