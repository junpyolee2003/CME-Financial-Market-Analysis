"""End-to-end ingestion orchestration: fetch, normalize, atomic store, timestamps."""
from __future__ import annotations

from datetime import datetime, timezone

from services.api.registry import MACRO_SERIES
from .providers import CFTCAdapter,EIAAdapter,EIA_SERIES,FREDAdapter,CFTC_CONTRACTS
from .sec import SECCompanyFactsAdapter
from .store import RuntimeStateStore


class UpdateManager:
    def __init__(self,store: RuntimeStateStore | None=None): self.store=store or RuntimeStateStore()
    def update_fred(self,series_ids: list[str] | None=None) -> list[dict]:
        ids=series_ids or [spec.dataset_id for spec in MACRO_SERIES if spec.provider_id=="fred"]
        adapter=FREDAdapter(); return [self._persist("fred",series_id,lambda series_id=series_id:adapter.fetch(series_id)) for series_id in ids]
    def update_eia(self,dataset_ids: list[str] | None=None) -> list[dict]:
        wanted=set(dataset_ids or [spec.dataset_id for spec in EIA_SERIES]); adapter=EIAAdapter()
        return [self._persist("eia",spec.dataset_id,lambda spec=spec:adapter.fetch(spec)) for spec in EIA_SERIES if spec.dataset_id in wanted]
    def update_cftc(self,assets: list[str] | None=None) -> list[dict]:
        adapter=CFTCAdapter(); return [self._persist("cftc",f"{asset}_CFTC_POSITIONING",lambda asset=asset:adapter.fetch(asset)) for asset in (assets or list(CFTC_CONTRACTS))]
    def update_sec(self,tickers: list[str] | None=None) -> list[dict]:
        return SECCompanyFactsAdapter(store=self.store).refresh_proxy(tickers)
    def _persist(self,provider,dataset_id,fetcher):
        attempted=datetime.now(timezone.utc).isoformat()
        try:
            payload=fetcher(); path=self.store.write(provider,dataset_id,payload)
            return {"provider":provider,"dataset_id":dataset_id,"status":"SUCCESS","last_attempt":attempted,"last_successful_update":payload["last_successful_update"],"path":str(path)}
        except Exception as exc:
            return {"provider":provider,"dataset_id":dataset_id,"status":"FAILED","last_attempt":attempted,"last_successful_update":None,"error_type":type(exc).__name__}


def automated_dataset_ids() -> list[str]:
    fred=[spec.dataset_id for spec in MACRO_SERIES if spec.provider_id=="fred"]
    return fred+[spec.dataset_id for spec in EIA_SERIES]+[f"{asset}_CFTC_POSITIONING" for asset in CFTC_CONTRACTS]
