"""FastAPI application exposing versioned governed terminal state."""
from __future__ import annotations

import os
import asyncio

from fastapi import Body, FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from .assets import asset_payload,asset_state
from .charts import chart_payload,chart_registry_payload
from .health import health_payload, runtime_status_payload, system_status_payload
from .macro import overview_payload, regime_payload, series_envelope, series_registry_payload
from .providers import provider_registry
from .registry import ASSETS
from services.calendar.service import calendar_payload,event_payload
from services.integration import frozen
from services.runtime.store import RuntimeStateStore
from services.integration.futures_options import validate_identity
from datetime import datetime,timezone
from fastapi import HTTPException
from services.integration.dashboard import macro_detail, topbar, data_status
from services.runtime.notifications import channel_statuses, send_windows
from services.runtime.user_data import UserDataStore
from services.runtime.market_data import MarketDataError, fetch_binance_proxy_bars, fetch_binance_proxy_history, fetch_massive_bars, market_data_sources, stream_binance_proxy

app=FastAPI(title=frozen.TITLE,version="1.0.0",docs_url="/api/docs",openapi_url="/api/openapi.json")


@app.get("/api/v1/models")
async def models(): return frozen.models()


@app.get("/api/v1/assets/{asset_id}/forecast")
async def forecast_contract(asset_id: str): return frozen.forecast(asset_id) or {"status":"NO_DATA"}


@app.get("/api/v1/assets/{asset_id}/strategy")
async def strategy_contract(asset_id: str): return frozen.strategy(asset_id) or {"status":"NO_DATA"}


@app.get("/api/v1/assets/{asset_id}/risk")
async def risk_contract(asset_id: str):
    item=frozen.strategy(asset_id)
    return {k:item[k] for k in ["return_risk_levels","position_sizing_contract","blocker_reasons","execution_status","provenance"]} if item else {"status":"NO_DATA"}


@app.get("/api/v1/portfolio/risk")
async def portfolio_contract(): return frozen.portfolio()


@app.get("/api/v1/dashboard/topbar")
async def dashboard_topbar(): return topbar()


@app.get("/api/v1/dashboard/macro")
async def dashboard_macro(): return macro_detail()
origins=os.getenv("TERMINAL_CORS_ORIGINS","http://127.0.0.1:3000,http://localhost:3000").split(",")
app.add_middleware(CORSMiddleware,allow_origins=[x.strip() for x in origins if x.strip()],allow_credentials=False,allow_methods=["GET","POST","DELETE"],allow_headers=["Content-Type","Authorization"])


@app.get("/api/v1/health")
async def health(): return health_payload()


@app.get("/api/v1/providers")
async def providers():
    from services.runtime.automation_status import canonical_automation_status
    return {"providers":[p.model_dump(mode="json") for p in provider_registry()],"automation_contract":canonical_automation_status()}


@app.get("/api/v1/macro/overview")
async def macro_overview(): return overview_payload()


@app.get("/api/v1/macro/regime")
async def macro_regime(): return regime_payload()


@app.get("/api/v1/macro/reduced-regime")
async def macro_reduced_regime():
    from services.runtime.reduced_macro import reduced_macro_context
    return reduced_macro_context()


@app.get("/api/v1/macro/operational-regime")
async def macro_operational_regime():
    from services.integration.live_analysis import operational_regime_overlay
    return operational_regime_overlay()


@app.get("/api/v1/macro/series")
async def macro_series(): return {"series":series_registry_payload()}


@app.get("/api/v1/macro/series/{dataset_id}")
async def macro_series_detail(dataset_id: str): return series_envelope(dataset_id.upper()).model_dump(mode="json")


@app.get("/api/v1/assets")
async def assets(): return {"assets":[a.model_dump() for a in ASSETS]}


@app.get("/api/v1/nq/universe")
async def nq_current_universe():
    from services.runtime.universe import current_universe_payload
    return current_universe_payload()


@app.get("/api/v1/assets/{asset_id}")
async def asset(asset_id: str):
    payload=asset_payload(asset_id)
    return payload if payload is not None else {"status":"NO_DATA","error":{"code":"NO_DATA","message_ko":"등록되지 않은 자산입니다."}}


@app.get("/api/v1/assets/{asset_id}/state")
async def asset_full_state(asset_id: str):
    state=asset_state(asset_id)
    return state.model_dump(mode="json") if state else {"status":"NO_DATA"}


def _asset_block(asset_id: str,block: str):
    state=asset_state(asset_id)
    return getattr(state,block).model_dump(mode="json") if state else {"status":"NO_DATA"}


@app.get("/api/v1/assets/{asset_id}/macro")
async def asset_macro(asset_id: str): return _asset_block(asset_id,"macro")


@app.get("/api/v1/assets/{asset_id}/fundamentals")
async def asset_fundamentals(asset_id: str): return _asset_block(asset_id,"fundamentals")


@app.get("/api/v1/assets/{asset_id}/technical")
async def asset_technical(asset_id: str): return _asset_block(asset_id,"technical")


@app.get("/api/v1/assets/{asset_id}/curve")
async def asset_curve(asset_id: str): return _asset_block(asset_id,"curve")


@app.get("/api/v1/assets/{asset_id}/positioning")
async def asset_positioning(asset_id: str): return _asset_block(asset_id,"positioning")


@app.get("/api/v1/assets/{asset_id}/options")
async def asset_options(asset_id: str): return _asset_block(asset_id,"options")


@app.get("/api/v1/assets/{asset_id}/cross-asset")
async def asset_cross_asset(asset_id: str): return _asset_block(asset_id,"cross_asset")


@app.get("/api/v1/assets/{asset_id}/historical-evidence")
async def asset_historical_evidence(asset_id: str): return _asset_block(asset_id,"historical_evidence")


@app.get("/api/v1/assets/{asset_id}/events")
async def asset_events(asset_id: str): return _asset_block(asset_id,"events")


@app.get("/api/v1/assets/{asset_id}/scenario-inputs")
async def asset_scenario_inputs(asset_id: str): return _asset_block(asset_id,"scenario_inputs")


@app.get("/api/v1/charts/registry")
async def charts_registry(): return chart_registry_payload()


@app.get("/api/v1/charts/{dataset_id}")
async def chart_data(dataset_id: str,start: str | None=None,end: str | None=None,interval: str="1D"):
    return chart_payload(dataset_id,start,end,interval)


@app.get("/api/v1/calendar")
async def calendar(start: str | None=None,end: str | None=None,event_type: str | None=None,asset: str | None=None):
    return calendar_payload(start,end,event_type,asset)


@app.get("/api/v1/calendar/{event_id}")
async def calendar_event(event_id: str):
    return event_payload(event_id) or {"status":"NO_DATA"}


@app.get("/api/v1/system/status")
async def system_status(): return system_status_payload()


@app.get("/api/v1/runtime/status")
async def runtime_status(): return runtime_status_payload()


@app.get("/api/v1/runtime/regime-diagnostics")
async def macro_regime_diagnostics():
    from services.runtime.regime_diagnostics import regime_diagnostics_payload
    return regime_diagnostics_payload()


@app.get("/api/v1/events/stream")
async def event_stream():
    async def updates():
        while True:
            yield "event: provider_status\ndata: {\"action\":\"refetch_runtime_status\"}\n\n"
            await asyncio.sleep(30)
    return StreamingResponse(updates(),media_type="text/event-stream",headers={"Cache-Control":"no-cache"})


@app.get("/api/v1/live/{asset}/{contract}/bars")
async def actual_bars(asset: str,contract: str,interval_seconds: int=60):
    try: validate_identity(asset,contract)
    except ValueError: raise HTTPException(422,"ACTUAL_MATCHING_FUTURES_REQUIRED")
    if interval_seconds not in (60,300,600,900,3600,14400): raise HTTPException(422,"UNSUPPORTED_INTERVAL")
    data=RuntimeStateStore().read("futures",f"{asset}_{contract}_{interval_seconds}")
    if not data: return {"status":"PROVIDER_REQUIRED","bars":[],"realtime_claim":False}
    now=datetime.now(timezone.utc)
    for bar in data["bars"]:
        bar["age_seconds"]=max(0,(now-datetime.fromisoformat(bar["source_timestamp"])).total_seconds())
        bar["freshness_status"]="STALE" if bar["age_seconds"]>max(300,interval_seconds*2) else "DELAYED" if bar["declared_delay_seconds"] else "UNKNOWN"
        bar["realtime_claim"]=False
    return data


@app.get("/api/v1/market-data/{asset}/sources")
async def market_sources(asset: str):
    try:
        return market_data_sources(asset)
    except MarketDataError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/api/v1/market-data/{asset}/bars")
async def market_bars(asset: str, source: str="binance_proxy", interval: str="5m", limit: int=1000, max_history: bool=False):
    try:
        if source == "binance_proxy":
            return fetch_binance_proxy_history(asset, interval) if max_history else fetch_binance_proxy_bars(asset, interval, limit)
        if source == "massive":
            return fetch_massive_bars(asset, interval, limit)
        raise MarketDataError(f"UNSUPPORTED_MARKET_SOURCE:{source}")
    except MarketDataError as exc:
        return {
            "status": "UNAVAILABLE",
            "asset": asset.upper(),
            "source": source,
            "interval": interval,
            "bars": [],
            "realtime_claim": False,
            "cme_realtime_claim": False,
            "message_ko": str(exc),
        }


@app.websocket("/api/v1/market-data/{asset}/live")
async def market_live(websocket: WebSocket, asset: str, interval: str="1m"):
    await websocket.accept()
    try:
        async for message in stream_binance_proxy(asset, interval):
            await websocket.send_json(message)
    except WebSocketDisconnect:
        return
    except Exception as exc:
        try:
            await websocket.send_json({
                "type": "error",
                "message_ko": f"실시간 Proxy 스트림 오류: {type(exc).__name__}",
                "realtime_claim": False,
                "cme_realtime_claim": False,
            })
            await websocket.close()
        except Exception:
            return


@app.get("/api/v1/dashboard/data-status")
async def dashboard_data_status(): return data_status()


@app.get("/api/v1/automation/audit")
async def dashboard_automation_audit():
    from services.integration.automation import automation_audit
    return automation_audit()


@app.get("/api/v1/notifications/status")
async def notification_status():
    return {"channels": [item.__dict__ for item in channel_statuses()]}


@app.post("/api/v1/notifications/windows")
async def windows_notification(payload: dict = Body(...)):
    if payload.get("enabled") is not True:
        raise HTTPException(422, "WINDOWS_NOTIFICATION_USER_OPT_IN_REQUIRED")
    title = str(payload.get("title") or "CME 알림")[:120]
    message = str(payload.get("message") or "")[:500]
    if not message:
        raise HTTPException(422, "WINDOWS_NOTIFICATION_MESSAGE_REQUIRED")
    return send_windows(title, message)


@app.get("/api/v1/user-state/{section}")
async def user_state(section: str):
    try:
        payload = UserDataStore().read(section)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"section": section, "payload": payload, "source_role": "LOCAL_USER_DATA_NOT_RESEARCH_INPUT"}


@app.post("/api/v1/user-state/{section}")
async def save_user_state(section: str, payload: dict = Body(...)):
    try:
        UserDataStore().write(section, payload)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"section": section, "saved": True, "storage": "data/runtime/user-data", "research_model_input": False}


@app.delete("/api/v1/user-state/{section}")
async def delete_user_state(section: str):
    try:
        deleted = UserDataStore().delete(section)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"section": section, "deleted": deleted}



from .trading import router as trading_router
app.include_router(trading_router)


@app.get("/api/v1/axis1/nq")
async def axis1_nq():
    from services.axis1.operational import analyze
    return await asyncio.to_thread(analyze)


@app.get("/api/v1/axis1/news")
async def axis1_news():
    from services.axis1.news import state
    return state()


@app.get("/api/v1/axis1/evidence")
async def axis1_evidence(asset: str | None = None):
    from services.axis1.evidence import catalog
    return catalog(asset)


@app.get("/api/v1/axis1/evidence/{evidence_id}")
async def axis1_evidence_detail(evidence_id: str, offset: int = 0, limit: int = 25):
    from services.axis1.evidence import detail
    try: return await asyncio.to_thread(detail,evidence_id,offset,limit)
    except KeyError: raise HTTPException(status_code=404,detail="EVIDENCE_NOT_FOUND")
