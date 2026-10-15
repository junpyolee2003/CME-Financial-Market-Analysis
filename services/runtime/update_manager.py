"""End-to-end ingestion orchestration: fetch, normalize, atomic store, timestamps."""
from __future__ import annotations

from datetime import datetime, timezone, timedelta
from concurrent.futures import ThreadPoolExecutor

from services.api.registry import MACRO_SERIES
from .providers import CFTCAdapter,EIAAdapter,EIA_SERIES,FREDAdapter,CFTC_CONTRACTS
from .market import YahooMarketContextAdapter, MARKET_SYMBOLS
from .fast_market import FAST_MARKET_ASSETS, refresh_fast_market_overlay
from .sec import SECCompanyFactsAdapter
from .universe import refresh_current_universe
from .regime import refresh_operational_regime
from .store import RuntimeStateStore


class UpdateManager:
    def __init__(self,store: RuntimeStateStore | None=None): self.store=store or RuntimeStateStore()
    def update_fred(self,series_ids: list[str] | None=None) -> list[dict]:
        ids=series_ids or [spec.dataset_id for spec in MACRO_SERIES if spec.provider_id=="fred"]
        adapter=FREDAdapter()
        specs={s.dataset_id:s for s in MACRO_SERIES}
        def fetch_series(dataset):
            symbol=specs[dataset].symbol if dataset in specs else dataset
            data=adapter.fetch(symbol);data.update(dataset_id=dataset,source_series_id=symbol)
            return data
        # Independent failures do not serialize the entire public-source batch.
        with ThreadPoolExecutor(max_workers=4) as pool:
            results=list(pool.map(lambda key:self._persist("fred",key,lambda:fetch_series(key)),ids))
        # Re-evaluate the independent, descriptive macro fallback even if some
        # FRED sources fail.  A derived model failure must not overwrite
        # successful official collection or the frozen-v2 research artifacts.
        try:
            from .reduced_macro import reduced_macro_context, DATASET_ID
            self.store.write("regime",DATASET_ID,reduced_macro_context(store=self.store))
            from services.axis1.operational import refresh
            refresh(self.store)
        except Exception:
            pass  # Request-time inference will still report input insufficiency.
        return results
    def update_eia(self,dataset_ids: list[str] | None=None) -> list[dict]:
        wanted=set(dataset_ids or [spec.dataset_id for spec in EIA_SERIES]); adapter=EIAAdapter()
        return [self._persist("eia",spec.dataset_id,lambda spec=spec:adapter.fetch(spec)) for spec in EIA_SERIES if spec.dataset_id in wanted]
    def update_cftc(self,assets: list[str] | None=None) -> list[dict]:
        adapter=CFTCAdapter(); return [self._persist("cftc",f"{asset}_CFTC_POSITIONING",lambda asset=asset:adapter.fetch(asset)) for asset in (assets or list(CFTC_CONTRACTS))]
    def update_sec(self,tickers: list[str] | None=None) -> list[dict]:
        return SECCompanyFactsAdapter(store=self.store).refresh_proxy(tickers)
    def update_market(self,keys: list[str] | None=None) -> list[dict]:
        adapter=YahooMarketContextAdapter()
        wanted=keys or list(MARKET_SYMBOLS)
        return [self._persist("market",f"{key}_AUTO_AUX",lambda key=key:adapter.fetch(key)) for key in wanted]
    def update_fast_market(self,assets: list[str] | None=None) -> list[dict]:
        wanted=assets or list(FAST_MARKET_ASSETS)
        return [self._persist("fast_market",f"{asset}_FAST_MARKET_OVERLAY",lambda asset=asset:refresh_fast_market_overlay(asset)) for asset in wanted]
    def update_universe(self):
        return self._persist("universe","CURRENT_NDX_UNIVERSE",refresh_current_universe)
    def update_regime(self):
        attempted=datetime.now(timezone.utc).isoformat()
        dataset_id="CURRENT_OPERATIONAL_REGIME"
        try:
            payload=refresh_operational_regime(self.store)
            path=self.store.write("regime",dataset_id,payload)
            refresh_status=str(payload.get("refresh_status",""))
            retained=refresh_status.startswith("RETAINED_LAST_GOOD")
            status=("DEGRADED_RETAINED_LAST_GOOD" if retained
                    else "PARTIAL_SUCCESS" if refresh_status=="SUCCESS_MODEL_PARTIAL_COLLECTOR"
                    else "SUCCESS")
            result={"provider":"regime","dataset_id":dataset_id,"status":status,"last_attempt":attempted,
                    "last_successful_update":payload.get("last_successful_update"),"path":str(path)}
            self._health("regime",dataset_id,result,attempted)
            return result
        except Exception as exc:
            result={"provider":"regime","dataset_id":dataset_id,"status":"FAILED","last_attempt":attempted,
                    "last_successful_update":None,"error_type":type(exc).__name__}
            self._health("regime",dataset_id,result,attempted)
            return result
    def update_calendar(self):
        from services.calendar.future import refresh_all
        return refresh_all(self.store)
    def update_context(self):
        from .context import yahoo_context
        return [self._persist("yahoo","DXY",yahoo_context)]
    def update_weather(self):
        from .noaa import noaa_degree_day_context
        return self._persist("noaa","NOAA_WEEKLY_DEGREE_DAYS",noaa_degree_day_context)
    def _persist(self,provider,dataset_id,fetcher):
        attempted=datetime.now(timezone.utc).isoformat()
        try:
            payload=fetcher()
            from .clocks import utc
            success=utc(payload.get("last_successful_update"))
            if success is None or not 0 <= (datetime.now(timezone.utc)-success).total_seconds() <= 48*3600:
                raise ValueError("INVALID_PROVIDER_SUCCESS_CLOCK")
            path=self.store.write(provider,dataset_id,payload)
            result={"provider":provider,"dataset_id":dataset_id,"status":"SUCCESS","last_attempt":attempted,"last_successful_update":payload["last_successful_update"],"path":str(path)}
            if provider in {"fred","market","eia","cftc","noaa"}:
                from services.axis1.operational import refresh
                result["axis1_derived"]=refresh(self.store)
            self._health(provider,dataset_id,result,attempted)
            return result
        except Exception as exc:
            result={"provider":provider,"dataset_id":dataset_id,"status":"FAILED","last_attempt":attempted,"last_successful_update":None,"error_type":type(exc).__name__}
            self._health(provider,dataset_id,result,attempted)
            return result

    def _health(self,provider,dataset,result,attempted):
        prior=self.store.read(provider,dataset) or {}
        cadence=60 if provider=="fast_market" else 900 if provider=="market" else 21600 if provider in {"fred","yahoo"} else 86400
        self.store.write("health",f"{provider}_{dataset}",{k:v for k,v in result.items() if k!="path"}|{
            "last_attempt":attempted,"last_successful_update":prior.get("last_successful_update"),
            "source_timestamp":prior.get("latest_observation_date") or prior.get("latest_observation_period") or prior.get("source_timestamp"),
            "data_clocks": __import__("services.runtime.clocks", fromlist=["clocks"]).clocks(prior),
            "received_at":prior.get("retrieved_at"),"next_retry_at":(datetime.fromisoformat(attempted)+timedelta(seconds=cadence)).isoformat(),
            "update_cadence_seconds":cadence,"error_message_safe":None if result["status"]=="SUCCESS" else ("새 운영 레짐 차단 · 마지막 정상 결과 보존" if result["status"]=="DEGRADED_RETAINED_LAST_GOOD" else "수집 실패 · 기존 검증 자료 보존")})


def automated_dataset_ids() -> list[str]:
    fred=[spec.dataset_id for spec in MACRO_SERIES if spec.provider_id=="fred"]
    return fred+[spec.dataset_id for spec in EIA_SERIES]+[f"{asset}_CFTC_POSITIONING" for asset in CFTC_CONTRACTS]
