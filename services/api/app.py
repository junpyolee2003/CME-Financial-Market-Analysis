"""FastAPI application exposing versioned governed terminal state."""
from __future__ import annotations

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .assets import asset_payload
from .charts import chart_registry_payload
from .health import health_payload, system_status_payload
from .macro import overview_payload, regime_payload, series_envelope, series_registry_payload
from .providers import provider_registry
from .registry import ASSETS

app=FastAPI(title="CME Governed Analysis API",version="1.0.0",docs_url="/api/docs",openapi_url="/api/openapi.json")
origins=os.getenv("TERMINAL_CORS_ORIGINS","http://127.0.0.1:3000,http://localhost:3000").split(",")
app.add_middleware(CORSMiddleware,allow_origins=[x.strip() for x in origins if x.strip()],allow_credentials=False,allow_methods=["GET"],allow_headers=["Content-Type"])


@app.get("/api/v1/health")
async def health(): return health_payload()


@app.get("/api/v1/providers")
async def providers(): return {"providers":[p.model_dump(mode="json") for p in provider_registry()]}


@app.get("/api/v1/macro/overview")
async def macro_overview(): return overview_payload()


@app.get("/api/v1/macro/regime")
async def macro_regime(): return regime_payload()


@app.get("/api/v1/macro/series")
async def macro_series(): return {"series":series_registry_payload()}


@app.get("/api/v1/macro/series/{dataset_id}")
async def macro_series_detail(dataset_id: str): return series_envelope(dataset_id.upper()).model_dump(mode="json")


@app.get("/api/v1/assets")
async def assets(): return {"assets":[a.model_dump() for a in ASSETS]}


@app.get("/api/v1/assets/{asset_id}")
async def asset(asset_id: str):
    payload=asset_payload(asset_id)
    return payload if payload is not None else {"status":"NO_DATA","error":{"code":"NO_DATA","message_ko":"등록되지 않은 자산입니다."}}


@app.get("/api/v1/charts/registry")
async def charts_registry(): return chart_registry_payload()


@app.get("/api/v1/system/status")
async def system_status(): return system_status_payload()
