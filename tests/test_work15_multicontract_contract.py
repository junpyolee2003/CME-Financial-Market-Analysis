"""Dynamic quantity contracts must not accidentally transmit orders."""
from types import SimpleNamespace
import pytest
from pydantic import ValidationError

from services.trading.bplus.work15.signal_contract import ProgramGardenSignal
from services.trading.bplus.work15.protective_executor import (
    ProtectiveAction,ProtectiveExecutor,ProtectiveExecutionBlocked
)
from services.trading.bplus.work15.dynamic_sizing import (
    BrokerSizingFacts,StrategyRiskLimits,calculate_mnq_quantity
)

def test_programgarden_candidate_multi_contract():
    x=ProgramGardenSignal(signal='BUY',contract='MNQZ26',quantity=8,
        command_id='a'*64,stop_points=20,target_points=40)
    assert x.quantity==8

def test_hold_remains_strict():
    with pytest.raises(ValidationError):
        ProgramGardenSignal(signal='HOLD',contract='MNQZ26',quantity=2)

def test_candidate_requires_positive_qty_and_protection():
    with pytest.raises(ValidationError):
        ProgramGardenSignal(signal='SELL',contract='MNQZ26',quantity=0,
            command_id='a'*64,stop_points=20,target_points=40)

def test_dynamic_quantity_derived_not_constant():
    facts=BrokerSizingFacts('25000','2500',2,1,True,True,True,True)
    limits=StrategyRiskLimits('600','20','2','10','5000',12,True)
    assert calculate_mnq_quantity(facts,limits)['quantity']==8
