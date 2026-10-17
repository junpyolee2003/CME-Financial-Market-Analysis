"""Credential-free competition telemetry; only authenticated FAKE halt mutates state."""
import hmac
import os
from fastapi import APIRouter,HTTPException,Request
from services.trading.monitor import status_payload,halt_paper
router=APIRouter(prefix='/api/v1/trading',tags=['competition development'])

@router.get('/status')
async def trading_status():
    return status_payload()

@router.get('/bplus')
async def bplus_status():
    from services.trading.bplus.telemetry import status
    return status()

@router.get('/bplus/numeric')
async def numeric_status():
    from services.trading.bplus.quant.registry import status
    return status()

@router.get('/bplus/exploratory')
async def exploratory_status():
    from services.trading.bplus.quant.retrospective.status import status
    return status()

@router.get('/bplus/core-ml')
async def core_ml_status():
    from services.trading.bplus.quant.core_ml.status import status
    return status()

@router.get('/bplus/r1')
async def r1_status():
    from services.trading.bplus.quant.r1.status import status
    return status()

@router.get('/bplus/w1')
async def w1_status():
    from services.trading.bplus.w1.status import status
    return status()

@router.get('/bplus/w2')
async def w2_status():
    from services.trading.bplus.w2.status import status
    return status()

@router.get('/{section}')
async def trading_section(section:str):
    payload=status_payload()
    if section not in {'orders','working_orders','position','events','equity_curve','decision','macro_context'}:
        raise HTTPException(404,'UNKNOWN_TRADING_SECTION')
    return {'mode':payload['mode'],'broker_mutations_enabled':False,section:payload.get(section)}

@router.post('/control/halt')
async def trading_halt(request:Request):
    expected=os.environ.get('MNQ_CONTROL_TOKEN','')
    provided=request.headers.get('authorization','')
    if len(expected)<32 or not hmac.compare_digest(provided,'Bearer '+expected):
        raise HTTPException(403,'AUTHENTICATED_PAPER_CONTROL_REQUIRED')
    from services.trading.bplus.telemetry import halt as halt_bplus
    legacy=halt_paper();bplus=halt_bplus()
    return {**legacy,'halted':legacy['halted'] or bplus['halted'],'bplus':bplus}
