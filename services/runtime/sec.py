"""SEC company-facts current wrapper, separate from frozen historical NDX membership."""
from __future__ import annotations

import json
import os
import time
import urllib.request
from datetime import datetime,timezone

from .store import RuntimeStateStore

CURRENT_PROXY_CIKS={"AAPL":"0000320193","MSFT":"0000789019","NVDA":"0001045810","AMZN":"0001018724","META":"0001326801","GOOGL":"0001652044","AVGO":"0001730168","TSLA":"0001318605"}


class SECCompanyFactsAdapter:
    provider_id="sec"
    def __init__(self,user_agent: str | None=None,store: RuntimeStateStore | None=None):
        self.user_agent=user_agent or os.getenv("SEC_USER_AGENT"); self.store=store or RuntimeStateStore()
    def fetch_company(self,ticker: str) -> dict:
        if not self.user_agent: raise RuntimeError("SEC_USER_AGENT_NOT_CONFIGURED")
        ticker=ticker.upper(); cik=CURRENT_PROXY_CIKS[ticker]
        request=urllib.request.Request(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json",headers={"User-Agent":self.user_agent,"Accept":"application/json"})
        with urllib.request.urlopen(request,timeout=45) as response: raw=json.load(response)
        retrieved=datetime.now(timezone.utc).isoformat()
        payload={"schema_version":"1.0","dataset_id":f"SEC_COMPANY_FACTS_{ticker}","ticker":ticker,"cik":cik,"provider":"SEC",
            "source_role":"CURRENT_PROXY_UNIVERSE_NOT_HISTORICAL_MEMBERSHIP","retrieved_at":retrieved,"last_successful_update":retrieved,"entity_name":raw.get("entityName"),"facts":raw.get("facts",{})}
        self.store.write("sec",payload["dataset_id"],payload); time.sleep(0.11); return payload

    def refresh_proxy(self,tickers: list[str] | None=None) -> list[dict]:
        output=[]
        for ticker in tickers or list(CURRENT_PROXY_CIKS):
            try: self.fetch_company(ticker); output.append({"ticker":ticker,"status":"SUCCESS"})
            except Exception as exc: output.append({"ticker":ticker,"status":"FAILED","error_type":type(exc).__name__})
        return output
