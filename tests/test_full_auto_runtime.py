from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pandas as pd

from services.api.charts import chart_payload
from services.integration.automation import automation_audit
from services.integration.live_analysis import operational_regime_overlay, scenario_context
from services.runtime.regime import normalize_operational_summary
from services.integration.technical import technical_state
from services.runtime.market import YahooMarketContextAdapter
from services.runtime.sec import SECCompanyFactsAdapter
from services.runtime.store import RuntimeStateStore
from services.runtime.universe import refresh_current_universe
from services.runtime.noaa import parse_degree_day_summary
from services.runtime.automation_status import canonical_automation_status,record_job_attempt,record_job_result


def _bars(count=240):
    start=datetime(2026,1,1,tzinfo=timezone.utc)
    rows=[]
    for index in range(count):
        price=20000+index*5
        rows.append({
            "event_time":(start+timedelta(days=index)).isoformat(),
            "open":price-5.0,"high":price+10.0,"low":price-10.0,"close":price,
            "volume":1000.0+index,
        })
    return rows


def test_market_adapter_normalizes_auxiliary_without_realtime_claim(monkeypatch):
    stamps=[int(datetime(2026,10,1,tzinfo=timezone.utc).timestamp()),int(datetime(2026,10,2,tzinfo=timezone.utc).timestamp())]
    payload={"chart":{"result":[{
        "timestamp":stamps,
        "meta":{"regularMarketPrice":25010.0,"chartPreviousClose":24900.0,"regularMarketTime":stamps[-1]},
        "indicators":{"quote":[{"open":[24800,24950],"high":[24950,25100],"low":[24750,24900],"close":[24900,25000],"volume":[100,120]}]},
    }]}}
    seen={}
    def fake(url,params=None):
        seen["url"]=url;seen["params"]=params
        return json.dumps(payload)
    monkeypatch.setattr("services.runtime.market.fetch",fake)
    row=YahooMarketContextAdapter().fetch("NQ")
    assert "NQ%3DF" in seen["url"]
    assert row["asset"]=="NQ"
    assert row["actual_contract"] is False
    assert row["realtime_claim"] is False
    assert row["source_role"]=="AUXILIARY_CONTINUOUS_MARKET_CONTEXT"
    assert row["price"]==25010.0
    assert row["latest_bar_completion_status"]=="PROVIDER_DAILY_BAR_MAY_BE_INCOMPLETE"
    assert len(row["bars"])==2


def test_runtime_technical_and_chart_use_automatic_market_store(tmp_path,monkeypatch):
    monkeypatch.setenv("DASHBOARD_PROVIDER_STATE_DIR",str(tmp_path))
    store=RuntimeStateStore()
    bars=_bars()
    store.write("market","NQ_AUTO_AUX",{
        "dataset_id":"NQ_AUTO_AUX","asset":"NQ","symbol":"NQ=F","provider":"Yahoo Finance",
        "source_role":"AUXILIARY_CONTINUOUS_MARKET_CONTEXT","source_timestamp":bars[-1]["event_time"],
        "latest_observation_date":bars[-1]["event_time"][:10],"retrieved_at":datetime.now(timezone.utc).isoformat(),
        "last_successful_update":datetime.now(timezone.utc).isoformat(),"actual_contract":False,
        "realtime_claim":False,"latest_bar_completion_status":"PROVIDER_DAILY_BAR_MAY_BE_INCOMPLETE","bars":bars,
    })
    state=technical_state("NQ")
    assert state["historical_or_current"]=="CURRENT_OPERATIONAL_STATE"
    assert state["automatic_update_status"]=="IMPLEMENTED_15_MINUTE_MARKET_REFRESH"
    assert state["valid_for_actual_contract_execution"] is False
    assert state["indicators"]["MA200"] is not None
    chart=chart_payload("NQ_AUTO_AUX")
    assert chart["automatic_update"] is True
    assert chart["actual_contract"] is False
    assert chart["realtime_claim"] is False
    assert chart["bar_completion_status"]=="PROVIDER_DAILY_BAR_MAY_BE_INCOMPLETE"
    assert len(chart["bars"])>200


def test_operational_regime_and_scenario_are_current_but_never_refit(tmp_path,monkeypatch):
    monkeypatch.setenv("DASHBOARD_PROVIDER_STATE_DIR",str(tmp_path))
    store=RuntimeStateStore()
    for dataset,values in {
        "GDPC1":[100,101],"UNRATE":[4.2,4.1],"ICSA":[230,228,226,224,220],
        "CPILFENS":[300,301],"PCEPILFE":[120,121],"T10YIE":[2.2,2.3],
        "DGS10":[4.0,4.1],"DFII10":[1.8,1.9],"BAMLH0A0HYM2":[3.2,3.1],
    }.items():
        store.write("fred",dataset,{
            "dataset_id":dataset,"provider":"FRED","source_role":"CURRENT_OPERATIONAL_OFFICIAL",
            "retrieved_at":datetime.now(timezone.utc).isoformat(),"last_successful_update":datetime.now(timezone.utc).isoformat(),
            "latest_observation_date":"2026-10-02",
            "observations":[{"observation_date":f"2026-09-{20+i:02d}","value":value} for i,value in enumerate(values)],
        })
    bars=_bars(30)
    for key,delta in [("NQ",100),("VIX",-1)]:
        local=[dict(row) for row in bars]
        price=local[-1]["close"]
        store.write("market",f"{key}_AUTO_AUX",{
            "dataset_id":f"{key}_AUTO_AUX","asset":key,"provider":"Yahoo Finance","source_role":"AUXILIARY_CONTINUOUS_MARKET_CONTEXT",
            "price":price,"previous_close":price-delta,"change":delta,"change_pct":delta/(price-delta),
            "source_timestamp":local[-1]["event_time"],"retrieved_at":datetime.now(timezone.utc).isoformat(),
            "last_successful_update":datetime.now(timezone.utc).isoformat(),"bars":local,
        })
    store.write("cftc","NQ_CFTC_POSITIONING",{
        "dataset_id":"NQ_CFTC_POSITIONING","last_successful_update":datetime.now(timezone.utc).isoformat(),
        "records":[{"report_date":"2026-10-02","net_pct_oi":0.1}],
    })
    regime=operational_regime_overlay()
    assert regime["refit_performed"] is False
    assert regime["source_mode"]=="OPERATIONAL_HEURISTIC_OVERLAY_NOT_FROZEN_MODEL"
    scenario=scenario_context("NQ",{"indicators":{"trend_state":"TREND_UP"}})
    assert scenario["numeric_probability"] is None
    assert scenario["trade_signal"] is None
    assert scenario["frozen_strategy_overridden"] is False


def test_sec_compact_latest_metric_selection():
    raw={"facts":{"us-gaap":{"Revenues":{"units":{"USD":[
        {"val":100,"end":"2026-03-31","filed":"2026-04-20","form":"10-Q"},
        {"val":120,"end":"2026-06-30","filed":"2026-07-20","form":"10-Q"},
    ]}}}}}
    row=SECCompanyFactsAdapter._latest_metric(raw,[("us-gaap","Revenues")])
    assert row["value"]==120
    assert row["period_end"]=="2026-06-30"
    assert row["prior_year_value"] is None


def test_runtime_universe_payload_is_json_safe(monkeypatch):
    frame=pd.DataFrame([{
        "ticker":"AAPL","company_name":"APPLE INC","index_weight":0.07,
        "as_of_date":"2026-10-04","source":"fixture","source_role":"PROXY_QQQ_HOLDINGS",
        "historical_research_allowed":False,"current_dashboard_allowed":True,
    }])
    monkeypatch.setattr(
        "services.runtime.universe.NasdaqUniverseProvider.fetch",
        lambda self,as_of:frame,
    )
    payload=refresh_current_universe()
    assert payload["constituent_count"]==1
    assert payload["official_membership_claim"] is False
    json.dumps(payload)


def test_automation_audit_has_explicit_auto_frozen_and_entitlement_boundaries():
    audit=automation_audit()
    rows={row["component"]:row for row in audit["rows"]}
    assert rows["official_event_calendar"]["status"]=="AUTO"
    assert rows["auxiliary_market_context"]["status"]=="AUTO"
    assert rows["automatic_technical_analysis"]["status"]=="AUTO_DERIVED"
    assert rows["part6c_validated_forecast"]["status"]=="FROZEN"
    assert rows["part7_validated_strategy"]["status"]=="FROZEN"
    assert rows["actual_cme_contract_quotes"]["status"]=="PROVIDER_REQUIRED"
    assert rows["futures_options_chain"]["status"]=="PROVIDER_REQUIRED"
    assert set(audit["automation_contract"]["allowed_classifications"])=={"AUTO","AUTO_DERIVED","FROZEN","PROVIDER_REQUIRED","SOURCE_GAP","STATIC"}
    assert audit["frozen_parts_6b_6c_7_mutated"] is False
    assert audit["actual_cme_realtime_claim"] is False
    assert audit["external_source_gaps_explicit"] is True


def test_validated_operational_regime_summary_preserves_frozen_calibration_contract(tmp_path,monkeypatch):
    monkeypatch.setenv("DASHBOARD_PROVIDER_STATE_DIR",str(tmp_path))
    summary={
        "status":"ok","effective_date":"2026-10-02","requested_as_of":"2026-10-04",
        "recorded_at":"2026-10-04T00:00:00+00:00","baseline_id":"macro_regime_v2_2026-09-23",
        "baseline_verified":True,"calibration_rows":194,"training_unchanged":True,
        "latest":{"Final_Regime":"High_Inflation_Slowdown","KMeans_Macro_Regime":"High_Inflation_Slowdown",
                  "Economic_Engine_Regime":"High_Inflation_Slowdown","Risk_Overlay":"Mixed_Neutral",
                  "Final_Confidence":0.2,"Data_Status":"Partial_Month_Snapshot"},
    }
    payload=normalize_operational_summary(summary,refresh_status="SUCCESS")
    RuntimeStateStore().write("regime","CURRENT_OPERATIONAL_REGIME",payload)
    selected=operational_regime_overlay()
    assert selected["source_mode"]=="FROZEN_V2_OPERATIONAL_EXTENSION"
    assert selected["calibration_rows"]==194
    assert selected["calibration_sample_unchanged"] is True
    assert selected["new_data_fit_performed"] is False
    assert selected["final_regime"]=="High_Inflation_Slowdown"


def test_sec_same_fiscal_period_yoy_is_calculated_only_with_positive_prior():
    raw={"facts":{"us-gaap":{"Revenues":{"units":{"USD":[
        {"val":100,"end":"2025-06-30","filed":"2025-07-20","form":"10-Q","fy":2025,"fp":"Q2"},
        {"val":120,"end":"2026-06-30","filed":"2026-07-20","form":"10-Q","fy":2026,"fp":"Q2"},
    ]}}}}}
    row=SECCompanyFactsAdapter._latest_metric(raw,[("us-gaap","Revenues")])
    assert row["prior_year_value"]==100
    assert row["prior_period_end"]=="2025-06-30"
    assert row["yoy_change"]==0.2


def test_operational_technical_does_not_silently_use_frozen_bars(tmp_path,monkeypatch):
    monkeypatch.setenv("DASHBOARD_PROVIDER_STATE_DIR",str(tmp_path))
    state=technical_state("NQ")
    assert state["historical_or_current"]=="UNAVAILABLE"
    assert state["indicators"]=={}
    assert state["frozen_research_view_available"] is True
    assert state["frozen_research_dataset_id"]=="NQ_CONTINUOUS_RESEARCH"


def test_canonical_scheduler_contract_includes_every_job_and_last_good(tmp_path,monkeypatch):
    monkeypatch.setenv("DASHBOARD_PROVIDER_STATE_DIR",str(tmp_path))
    store=RuntimeStateStore();attempt="2026-10-04T00:00:00+00:00"
    record_job_attempt(store,"market",attempt)
    record_job_result(store,"market",attempt,[{"status":"FAILED"}])
    contract=canonical_automation_status(store)
    jobs={row["provider_job_id"]:row for row in contract["jobs"]}
    assert {"calendar","market","fast_market","context","fred","eia","cftc","universe","sec","regime","weather"} <= set(jobs)
    assert jobs["regime"]["classification"]=="AUTO_DERIVED"
    assert jobs["market"]["latest_status"]=="FAILED"


def test_noaa_degree_day_parser_uses_explicit_national_rows():
    header="LAST DATE OF DATA COLLECTION PERIOD IS SEP 26, 2026\n"
    hdd=header+"GAS HOME HEATING CUSTOMER WEIGHTED\n UNITED STATES 25 -3 17 47 -46 -10 -999 -999\nOIL HOME HEATING CUSTOMER WEIGHTED\n"
    cdd=header+" UNITED STATES 35 7 -10 1412 284 144 25 11\n"
    parsed_hdd=parse_degree_day_summary(hdd,"HDD")
    parsed_cdd=parse_degree_day_summary(cdd,"CDD")
    assert parsed_hdd["weighting"]=="GAS_HOME_HEATING_CUSTOMER_WEIGHTED"
    assert parsed_hdd["weekly_total"]==25
    assert parsed_hdd["cumulative_deviation_from_normal_pct"] is None
    assert parsed_cdd["weekly_total"]==35
    assert parsed_cdd["observation_period_end"]=="2026-09-26"


def test_macro_registry_does_not_promote_cross_asset_runtime_into_frozen_compare_ids(tmp_path,monkeypatch):
    monkeypatch.setenv("DASHBOARD_PROVIDER_STATE_DIR",str(tmp_path))
    store=RuntimeStateStore()
    now=datetime.now(timezone.utc).isoformat()
    bars=_bars(30)
    for key in ("ES","HG"):
        store.write("market",f"{key}_AUTO_AUX",{
            "dataset_id":f"{key}_AUTO_AUX","asset":key,"provider":"Yahoo Finance",
            "source_role":"AUXILIARY_CONTINUOUS_MARKET_CONTEXT",
            "source_timestamp":bars[-1]["event_time"],"retrieved_at":now,
            "last_successful_update":now,"bars":bars,
        })
    from services.api.macro import series_registry_payload
    rows={row["dataset_id"]:row for row in series_registry_payload()}
    assert rows["ES_AUX"]["current_runtime_available"] is False
    assert rows["HG_AUX"]["current_runtime_available"] is False
    assert rows["ES_AUX"]["current_classification"]=="FROZEN"
    assert rows["HG_AUX"]["current_classification"]=="FROZEN"


def test_unavailable_operational_technical_component_reports_unavailable_freshness(tmp_path,monkeypatch):
    monkeypatch.setenv("DASHBOARD_PROVIDER_STATE_DIR",str(tmp_path))
    from services.api.assets import asset_state
    state=asset_state("NQ")
    assert state.technical.status=="AUTOMATIC_MARKET_CONTEXT_UNAVAILABLE"
    assert state.technical.freshness_status.value=="UNAVAILABLE"



def test_fast_market_overlay_modifies_operational_context_without_overwriting_frozen_strategy(tmp_path,monkeypatch):
    monkeypatch.setenv("DASHBOARD_PROVIDER_STATE_DIR",str(tmp_path))
    store=RuntimeStateStore()
    now=datetime.now(timezone.utc).isoformat()
    store.write("fast_market","NQ_FAST_MARKET_OVERLAY",{
        "dataset_id":"NQ_FAST_MARKET_OVERLAY",
        "asset":"NQ",
        "provider":"Binance Futures TradFi",
        "source_role":"REALTIME_TRADFI_PROXY_NOT_CME",
        "source_timestamp":now,
        "retrieved_at":now,
        "last_successful_update":now,
        "actual_contract":False,
        "cme_realtime_claim":False,
        "directional_state":"BEARISH_INTRADAY",
        "directional_score":-0.8,
        "volatility_state":"VOLATILITY_EXPANSION",
        "volume_state":"HIGH_PROXY_VOLUME",
    })
    scenario=scenario_context(
        "NQ",
        {"indicators":{"trend_state":"TREND_UP"}},
        {"research_bias":"LONG"},
    )
    fast=[row for row in scenario["factors"] if row["factor"]=="fast_market_intraday_proxy"][0]
    assert fast["state"]=="ADVERSE"
    modifier=scenario["operational_strategy_modifier"]
    assert modifier["alignment"]=="CONFLICTS_WITH_FROZEN_RESEARCH_BIAS"
    assert modifier["action_modifier"]=="WAIT_OR_REDUCE_CONVICTION"
    assert modifier["trade_signal"] is None
    assert modifier["frozen_strategy_overridden"] is False


def test_axis1_empty_source_result_does_not_claim_success(tmp_path):
    store = RuntimeStateStore(tmp_path)
    at = datetime.now(timezone.utc).isoformat()
    record_job_attempt(store, "market", at)
    record_job_result(store, "market", at, [])
    job = {row["provider_job_id"]: row for row in canonical_automation_status(store)["jobs"]}["market"]
    assert job["latest_status"] == "FAILED"
    assert job["last_successful_update"] is None
    assert job["latest_error_type"] == "NO_EXPLICIT_SUCCESS"


def test_axis1_partial_calendar_and_unavailable_source_are_not_fully_healthy(tmp_path):
    store = RuntimeStateStore(tmp_path)
    at = datetime.now(timezone.utc).isoformat()
    record_job_attempt(store, "calendar", at)
    record_job_result(store, "calendar", at, [
        {"status": "VERIFIED_FUTURE_SCHEDULE"},
        {"status": "SOURCE_ERROR", "error_type": "HTTPError"},
    ])
    record_job_attempt(store, "regime", at)
    record_job_result(store, "regime", at, {"status": "PROVIDER_UNAVAILABLE"})
    jobs = {row["provider_job_id"]: row for row in canonical_automation_status(store)["jobs"]}
    assert jobs["calendar"]["latest_status"] == "PARTIAL_SUCCESS"
    assert jobs["calendar"]["latest_error_type"] == "HTTPError"
    assert jobs["regime"]["latest_status"] == "FAILED"


def test_axis1_runtime_health_requires_every_job_not_one_success(monkeypatch):
    from services.api.health import runtime_status_payload
    from services.runtime.automation_status import JOB_CONTRACTS
    rows = [
        {"provider_job_id": job, "latest_status": "SUCCESS",
         "freshness_status": "CURRENT_SCHEDULED"}
        for job in JOB_CONTRACTS
    ]
    monkeypatch.setattr(
        "services.api.health.canonical_automation_status",
        lambda: {"jobs": rows},
    )
    assert runtime_status_payload()["status"] == "OPERATIONAL"
    rows[-1] = {**rows[-1], "latest_status": "FAILED", "freshness_status": "UNAVAILABLE"}
    result = runtime_status_payload()
    assert result["status"] == "PARTIAL_OPERATIONAL"
    assert result["all_scheduled_jobs_healthy"] is False
    assert rows[-1]["provider_job_id"] in result["unhealthy_job_ids"]


def test_axis1_fast_market_staleness_and_core_score_guard(tmp_path, monkeypatch):
    monkeypatch.setenv("DASHBOARD_PROVIDER_STATE_DIR", str(tmp_path))
    monkeypatch.setattr(
        "services.integration.live_analysis.operational_regime_overlay",
        lambda: {"risk_overlay": "Mixed_Neutral"},
    )
    store = RuntimeStateStore()
    now = datetime.now(timezone.utc)
    payload = {
        "source_role": "REALTIME_TRADFI_PROXY_NOT_CME",
        "source_timestamp": (now - timedelta(minutes=15)).isoformat(),
        "last_successful_update": now.isoformat(),
        "directional_state": "BEARISH_INTRADAY",
        "directional_score": -0.8,
    }
    store.write("fast_market", "NQ_FAST_MARKET_OVERLAY", payload)
    base = scenario_context("NQ", {"indicators": {"trend_state": "TREND_UP"}}, {"research_bias": "LONG"})
    old_factor = next(x for x in base["factors"] if x["factor"] == "fast_market_intraday_proxy")
    assert old_factor["state"] == "MIXED"
    assert old_factor["source_freshness"] == "STALE_OR_UNAVAILABLE"
    assert old_factor["core_scenario_score_input"] is False
    assert base["operational_strategy_modifier"]["action_modifier"] == "NO_FAST_CONFIRMATION"
    payload["source_timestamp"] = now.isoformat()
    store.write("fast_market", "NQ_FAST_MARKET_OVERLAY", payload)
    fresh = scenario_context("NQ", {"indicators": {"trend_state": "TREND_UP"}}, {"research_bias": "LONG"})
    fresh_factor = next(x for x in fresh["factors"] if x["factor"] == "fast_market_intraday_proxy")
    assert fresh_factor["state"] == "ADVERSE"
    assert fresh_factor["core_scenario_score_input"] is False
    assert fresh["ordinal_context"] == base["ordinal_context"]
    assert fresh["operational_strategy_modifier"]["action_modifier"] == "WAIT_OR_REDUCE_CONVICTION"


def test_axis1_macro_fallback_rejects_old_observations(tmp_path, monkeypatch):
    monkeypatch.setenv("DASHBOARD_PROVIDER_STATE_DIR", str(tmp_path))
    from services.integration.live_analysis import _direction
    store = RuntimeStateStore()
    now = datetime.now(timezone.utc)
    old_observations = [
        {"observation_date": (now - timedelta(days=21)).date().isoformat(), "value": 3.8},
        {"observation_date": (now - timedelta(days=20)).date().isoformat(), "value": 3.9},
    ]
    store.write("fred", "DGS10", {
        "last_successful_update": now.isoformat(),
        "observations": old_observations,
    })
    assert _direction("DGS10") is None
    fresh_observations = [
        {"observation_date": (now - timedelta(days=2)).date().isoformat(), "value": 3.8},
        {"observation_date": (now - timedelta(days=1)).date().isoformat(), "value": 3.9},
    ]
    store.write("fred", "DGS10", {
        "last_successful_update": now.isoformat(),
        "observations": fresh_observations,
    })
    assert _direction("DGS10") == 1
    store.write("fred", "DGS10", {
        "last_successful_update": (now - timedelta(days=3)).isoformat(),
        "observations": fresh_observations,
    })
    assert _direction("DGS10") is None


def test_axis1_macro_fallback_rejects_old_market_context():
    from services.integration.live_analysis import _current_daily_auxiliary
    now = datetime.now(timezone.utc)
    sample = {
        "source_role": "AUXILIARY_CONTINUOUS_MARKET_CONTEXT",
        "last_successful_update": now.isoformat(),
        "source_timestamp": (now - timedelta(hours=5)).isoformat(),
        "change": 10,
    }
    assert _current_daily_auxiliary(sample) is True
    sample["source_timestamp"] = (now - timedelta(days=8)).isoformat()
    assert _current_daily_auxiliary(sample) is False
