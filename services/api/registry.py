"""Single-source asset, chart, indicator, and macro-series registries."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .contracts import AssetIdentity, ChartDataset, FreshnessStatus, IndicatorDefinition

ROOT = Path(__file__).resolve().parents[2]

ASSETS = [
    AssetIdentity(asset_id="NQ", display_name_ko="NASDAQ-100", display_name_en="NASDAQ-100", exchange="CME", standard_symbol="NQ", micro_symbol="MNQ", asset_class="EQUITY_INDEX", price_unit="index points", preferred_current_contract_role="ACTUAL_CURRENT_CONTRACT", options_identity="NQ futures options", chart_group="EQUITY_INDEX", driver_profile_id="nq", production_status="PROVIDER_REQUIRED", current_contract_status="현재 실제 계약 시세 공급자 미연결", auxiliary_research_symbol="NQ=F"),
    AssetIdentity(asset_id="GC", display_name_ko="금", display_name_en="Gold", exchange="COMEX", standard_symbol="GC", micro_symbol="MGC", asset_class="METALS", price_unit="USD/troy oz", preferred_current_contract_role="ACTUAL_CURRENT_CONTRACT", options_identity="GC futures options", chart_group="METALS", driver_profile_id="gold", production_status="PROVIDER_REQUIRED", current_contract_status="현재 실제 계약 시세 공급자 미연결", auxiliary_research_symbol="GC=F"),
    AssetIdentity(asset_id="SI", display_name_ko="은", display_name_en="Silver", exchange="COMEX", standard_symbol="SI", micro_symbol="SIL", asset_class="METALS", price_unit="USD/troy oz", preferred_current_contract_role="ACTUAL_CURRENT_CONTRACT", options_identity="SI futures options", chart_group="METALS", driver_profile_id="silver", production_status="PROVIDER_REQUIRED", current_contract_status="현재 실제 계약 시세 공급자 미연결", auxiliary_research_symbol="SI=F"),
    AssetIdentity(asset_id="CL", display_name_ko="WTI", display_name_en="WTI Crude Oil", exchange="NYMEX", standard_symbol="CL", micro_symbol="MCL", asset_class="ENERGY", price_unit="USD/barrel", preferred_current_contract_role="ACTUAL_CURRENT_CONTRACT", options_identity="CL futures options", chart_group="ENERGY", driver_profile_id="wti", production_status="PROVIDER_REQUIRED", current_contract_status="현재 실제 계약 시세 공급자 미연결", auxiliary_research_symbol="CL=F"),
    AssetIdentity(asset_id="NG", display_name_ko="천연가스", display_name_en="Natural Gas", exchange="NYMEX", standard_symbol="NG", micro_symbol="MNG", asset_class="ENERGY", price_unit="USD/MMBtu", preferred_current_contract_role="ACTUAL_CURRENT_CONTRACT", options_identity="NG futures options", chart_group="ENERGY", driver_profile_id="natural_gas", production_status="PROVIDER_REQUIRED", current_contract_status="현재 실제 계약 시세 공급자 미연결", auxiliary_research_symbol="NG=F"),
]


@dataclass(frozen=True)
class MacroSeriesSpec:
    dataset_id: str
    display_name_ko: str
    display_name_en: str
    group: str
    provider_id: str
    symbol: str
    cadence: str
    source_role: str = "OFFICIAL_OR_GOVERNED"
    production_readiness: str = "READY"
    path: str | None = None


def _m(dataset_id, ko, en, group, provider="fred", symbol=None, cadence="DAILY", **kwargs):
    return MacroSeriesSpec(dataset_id, ko, en, group, provider, symbol or dataset_id, cadence, **kwargs)


MACRO_SERIES = [
    _m("HG_AUX", "구리 보조 종가", "Copper auxiliary close", "CROSS_ASSET", "yahoo", "HG=F", "EOD", source_role="CONTINUOUS_AUXILIARY", production_readiness="RESEARCH_ONLY", path="data/raw/yfinance/HG_F_continuous_aux.csv"),
    _m("ES_AUX", "S&P 500 보조 종가", "ES auxiliary close", "CROSS_ASSET", "yahoo", "ES=F", "EOD", source_role="CONTINUOUS_AUXILIARY", production_readiness="RESEARCH_ONLY", path="data/raw/yfinance/ES_F_continuous_aux.csv"),
    _m("WALCL", "연준 총자산", "Fed assets", "LIQUIDITY", cadence="WEEKLY"),
    _m("RRPONTSYD", "역레포 잔액", "Reverse repo", "LIQUIDITY"),
    _m("WTREGEN", "재무부 일반계정", "Treasury general account", "LIQUIDITY", cadence="WEEKLY"),
    _m("DFF", "연방기금 실효금리", "Effective Federal Funds Rate", "RATES"), _m("SOFR", "SOFR", "SOFR", "RATES"),
    _m("DGS2", "미국채 2년", "US Treasury 2Y", "RATES"), _m("DGS5", "미국채 5년", "US Treasury 5Y", "RATES"),
    _m("DGS10", "미국채 10년", "US Treasury 10Y", "RATES"), _m("DGS20", "미국채 20년", "US Treasury 20Y", "RATES", path="data/raw/frozen_baseline/DGS20.csv"),
    _m("DGS30", "미국채 30년", "US Treasury 30Y", "RATES"), _m("T10Y2Y", "10Y−2Y", "10Y minus 2Y", "RATES"),
    _m("T10Y3M", "10Y−3M", "10Y minus 3M", "RATES"), _m("DFII10", "미국 실질금리 10년", "US 10Y Real Yield", "RATES"),
    _m("T10YIE", "10년 기대인플레이션", "10Y Breakeven Inflation", "RATES"), _m("T5YIFR", "5년 후 5년 기대인플레이션", "5Y5Y Forward Inflation", "RATES"),
    _m("BAMLH0A0HYM2", "하이일드 OAS", "US High Yield OAS", "CREDIT"), _m("BAA10Y", "Baa−10년 국채", "Baa minus 10Y Treasury", "CREDIT"),
    _m("DXY", "달러 DXY", "US Dollar Index", "FX", "yahoo", "DX-Y.NYB", "EOD", source_role="CONTINUOUS_AUXILIARY", production_readiness="RESEARCH_ONLY", path="data/raw/yfinance/DX-Y.NYB_continuous_aux.csv"),
    _m("DTWEXBGS", "광의 달러 지수", "Broad Dollar Index", "FX", cadence="WEEKLY"), _m("DEXUSEU", "EUR/USD", "EUR/USD", "FX", cadence="WEEKLY"),
    _m("DEXJPUS", "USD/JPY", "USD/JPY", "FX", cadence="WEEKLY"), _m("DEXKOUS", "USD/KRW", "USD/KRW", "FX", cadence="WEEKLY"),
    _m("VIX", "VIX 변동성지수", "VIX", "VOLATILITY", "fred", "VIXCLS", "EOD", path="data/raw/fred/VIXCLS.csv"),
    _m("VXN", "나스닥-100 변동성지수", "NASDAQ-100 Volatility Index", "VOLATILITY", "fred", "VXNCLS", "EOD"),
    _m("MOVE", "MOVE", "MOVE Index", "VOLATILITY", "eodhd", "MOVE.INDX", "EOD", production_readiness="ENTITLEMENT_REQUIRED", path="data/raw/frozen_baseline/MOVE.csv"),
    _m("SKEW", "SKEW", "Cboe SKEW", "VOLATILITY", "cboe", "SKEW", "EOD", path="data/raw/frozen_baseline/SKEW.csv"),
    _m("VIX3M", "VIX3M", "Cboe 3M Volatility", "VOLATILITY", "cboe", "VIX3M", "EOD"),
    _m("VIX_TERM", "VIX/VIX3M", "VIX Term Ratio", "VOLATILITY", "derived", "VIX_TERM", "EOD", source_role="DERIVED"),
    _m("CPIAUCNS", "소비자물가 CPI", "Consumer Price Index", "MACRO", cadence="MONTHLY"),
    _m("CPILFENS", "근원 CPI", "Core CPI", "MACRO", cadence="MONTHLY"), _m("PPIFID", "최종수요 PPI", "Final Demand PPI", "MACRO", cadence="MONTHLY"),
    _m("PPICOR", "근원 PPI", "Core PPI", "MACRO", cadence="MONTHLY"), _m("PCEPI", "PCE 물가지수", "PCE Price Index", "MACRO", cadence="MONTHLY"),
    _m("PCEPILFE", "근원 PCE", "Core PCE", "MACRO", cadence="MONTHLY"), _m("GDP", "명목 GDP", "Nominal GDP", "MACRO", cadence="QUARTERLY"),
    _m("GDPC1", "실질 GDP", "Real GDP", "MACRO", cadence="QUARTERLY"), _m("UNRATE", "실업률", "Unemployment Rate", "MACRO", cadence="MONTHLY"),
    _m("ICSA", "신규 실업수당 청구", "Initial Claims", "MACRO", cadence="WEEKLY"),
    _m("ISM_MFG", "ISM 제조업", "ISM Manufacturing", "MACRO", "manual", "ISM_Manufacturing_PMI", "MONTHLY", source_role="MANUAL_RESEARCH", production_readiness="MIGRATION_REQUIRED"),
    _m("ISM_SVC", "ISM 서비스업", "ISM Services", "MACRO", "manual", "ISM_Services_PMI", "MONTHLY", source_role="MANUAL_RESEARCH", production_readiness="MIGRATION_REQUIRED"),
]


def macro_path(spec: MacroSeriesSpec) -> Path | None:
    if spec.path:
        candidate = ROOT / spec.path
        return candidate if candidate.is_file() else None
    candidate = ROOT / "data" / "raw" / "fred" / f"{spec.symbol}.csv"
    return candidate if candidate.exists() else None


def macro_chart_registry() -> list[ChartDataset]:
    from services.runtime.store import RuntimeStateStore
    store = RuntimeStateStore()
    out = []
    for spec in MACRO_SERIES:
        runtime = (
            store.read("fred", spec.dataset_id)
            if spec.provider_id == "fred"
            else store.read("yahoo", "DXY")
            if spec.dataset_id == "DXY"
            else None
        )
        tracked = macro_path(spec) is not None
        available = bool(runtime) or tracked
        frozen_tracked = (
            tracked
            and runtime is None
            and spec.dataset_id in {"MOVE","SKEW","VIX3M","ES_AUX","HG_AUX","DXY"}
        )
        intervals = {"DAILY":["1D"],"EOD":["1D"],"WEEKLY":["1W"],"MONTHLY":["1M"],"QUARTERLY":["3M"]}.get(spec.cadence,[])
        freshness = (
            FreshnessStatus.CURRENT_SCHEDULED
            if runtime and spec.provider_id == "fred"
            else FreshnessStatus.AUXILIARY
            if runtime or tracked
            else FreshnessStatus.UNAVAILABLE
        )
        hook_ready = spec.provider_id in {"fred", "cboe", "eodhd", "yahoo"}
        auto_implemented = spec.provider_id == "fred" or spec.dataset_id == "DXY"
        source_role = (
            runtime.get("source_role", spec.source_role)
            if runtime
            else "FROZEN_TRACKED_RESEARCH"
            if frozen_tracked
            else spec.source_role
        )
        out.append(ChartDataset(
            dataset_id=spec.dataset_id,
            display_name_ko=spec.display_name_ko+(" · 동결 연구" if frozen_tracked else ""),
            display_name_en=spec.display_name_en+(" · frozen research" if frozen_tracked else ""),
            asset_or_macro_group=spec.group,
            chart_available=available,
            chart_types_supported=["LINE"],
            available_intervals=intervals if available else [],
            ohlc_available=False,
            volume_available=False,
            indicator_compatible=False,
            compare_supported=True,
            event_overlay_supported=True,
            options_overlay_supported=False,
            provider_id=spec.provider_id,
            source_role=source_role,
            update_mode="SCHEDULED" if auto_implemented else "VERSIONED_RESEARCH" if frozen_tracked else "UNIMPLEMENTED",
            update_cadence=spec.cadence,
            freshness_status=freshness,
            AUTO_UPDATE_CAPABLE=auto_implemented,
            automatic_update_status="IMPLEMENTED" if auto_implemented else "FROZEN_RESEARCH_ONLY" if frozen_tracked else ("HOOK_READY_NOT_IMPLEMENTED" if hook_ready else "NOT_IMPLEMENTED"),
            provider_hook_status="YAHOO_DXY_AUTOMATIC" if spec.dataset_id=="DXY" else "PROVIDER_HOOK_READY" if hook_ready else "NO_PRODUCTION_HOOK",
            data_presence_status="RUNTIME_DATA_PRESENT" if runtime else "DATA_PRESENT_IN_TRACKED_BASELINE" if tracked else "NO_TRACKED_DATA",
            TEAM_PORTABLE=True,
            production_readiness="AUXILIARY_CURRENT_CONTEXT" if runtime and spec.dataset_id=="DXY" else spec.production_readiness,
        ))
    return out


def asset_chart_registry() -> list[ChartDataset]:
    from services.runtime.store import RuntimeStateStore
    store=RuntimeStateStore()
    rows=[]
    for a in ASSETS:
        runtime=store.read("market",f"{a.asset_id}_AUTO_AUX")
        rows.append(ChartDataset(
            dataset_id=f"{a.asset_id}_AUTO_AUX", display_name_ko=f"{a.display_name_ko} 자동 보조 연속선물",
            display_name_en=f"{a.display_name_en} automatic auxiliary continuous futures",
            asset_or_macro_group=a.asset_id, chart_available=bool(runtime), chart_types_supported=["CANDLE","LINE"],
            available_intervals=["1D","1W"], ohlc_available=True, volume_available=True, indicator_compatible=True,
            compare_supported=True,event_overlay_supported=True,options_overlay_supported=False,provider_id="market",
            source_role="AUXILIARY_CONTINUOUS_MARKET_CONTEXT",update_mode="SCHEDULED",update_cadence="15_MINUTES",
            freshness_status=FreshnessStatus.AUXILIARY if runtime else FreshnessStatus.UNAVAILABLE,AUTO_UPDATE_CAPABLE=True,
            automatic_update_status="IMPLEMENTED",provider_hook_status="YAHOO_AUXILIARY_AUTOMATIC",
            data_presence_status="RUNTIME_DATA_PRESENT" if runtime else "AWAITING_FIRST_AUTOMATIC_REFRESH",
            TEAM_PORTABLE=True,production_readiness="AUXILIARY_CURRENT_CONTEXT"))
        rows.append(ChartDataset(
            dataset_id=f"{a.asset_id}_CONTINUOUS_RESEARCH", display_name_ko=f"{a.display_name_ko} 보조 연속선물 · 동결",
            display_name_en=f"{a.display_name_en} frozen auxiliary continuous futures",
            asset_or_macro_group=a.asset_id, chart_available=True, chart_types_supported=["CANDLE","LINE"], available_intervals=["1D","1W"],
            ohlc_available=True,volume_available=True,indicator_compatible=True,compare_supported=True,event_overlay_supported=True,
            options_overlay_supported=False,provider_id="yahoo_auxiliary",source_role="CONTINUOUS_RESEARCH_SERIES",
            update_mode="VERSIONED_RESEARCH",update_cadence="EOD_SNAPSHOT",freshness_status=FreshnessStatus.AUXILIARY,
            AUTO_UPDATE_CAPABLE=False,automatic_update_status="FROZEN_RESEARCH_FALLBACK",provider_hook_status="TRACKED_BASELINE",
            data_presence_status="DATA_PRESENT_IN_TRACKED_BASELINE",TEAM_PORTABLE=True,production_readiness="RESEARCH_ONLY"))
    return rows


INDICATORS = [
    IndicatorDefinition(indicator_id="SMA", label_ko="단순이동평균", label_en="Simple Moving Average", default_parameters={"period":20}, supported_data_types=["OHLC"], render_location="OVERLAY", python_engine_source="src.nq.technical", validation_status="DETERMINISTIC_REUSED"),
    IndicatorDefinition(indicator_id="EMA", label_ko="지수이동평균", label_en="Exponential Moving Average", default_parameters={"period":20}, supported_data_types=["OHLC"], render_location="OVERLAY", python_engine_source="src.nq.technical", validation_status="DETERMINISTIC_REUSED"),
    IndicatorDefinition(indicator_id="BOLLINGER", label_ko="볼린저 밴드", label_en="Bollinger Bands", default_parameters={"period":20,"standard_deviations":2}, supported_data_types=["OHLC"], render_location="OVERLAY", python_engine_source="src.nq.technical", validation_status="DETERMINISTIC_REUSED"),
    IndicatorDefinition(indicator_id="SUPPORT_RESISTANCE", label_ko="지지·저항", label_en="Support / Resistance", default_parameters={}, supported_data_types=["OHLC"], render_location="OVERLAY", python_engine_source="src.nq.technical", validation_status="RESEARCH_CONTEXT"),
    IndicatorDefinition(indicator_id="TRENDLINE", label_ko="추세선", label_en="Trendline", default_parameters={}, supported_data_types=["OHLC"], render_location="OVERLAY", python_engine_source="src.nq.technical", validation_status="CONFIRMED_ANCHORS"),
    IndicatorDefinition(indicator_id="FIBONACCI", label_ko="피보나치", label_en="Fibonacci", default_parameters={}, supported_data_types=["OHLC"], render_location="OVERLAY", python_engine_source="src.nq.technical", validation_status="CONFIRMED_ANCHORS"),
    *[IndicatorDefinition(indicator_id=i, label_ko=ko, label_en=en, default_parameters=p, supported_data_types=["OHLCV"], render_location="LOWER_PANEL", python_engine_source="src.nq.technical", validation_status="DETERMINISTIC_REUSED") for i,ko,en,p in [
        ("VOLUME","거래량","Volume",{}),("RELATIVE_VOLUME","상대 거래량","Relative Volume",{"period":20}),("RSI","RSI","RSI",{"period":14}),
        ("MACD","MACD","MACD",{"fast":12,"slow":26,"signal":9}),("ATR","ATR","ATR",{"period":14}),("REALIZED_VOLATILITY","실현변동성","Realized Volatility",{"period":20})]],
]
