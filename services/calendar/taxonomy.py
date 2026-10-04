"""Full governed taxonomy. An unavailable source never removes its event type."""

TAXONOMY = {
    "CORE_PPI": ("ECONOMIC", "근원 생산자물가 · 별도 일정 확인 필요", ["bls"]),
    "CPI": ("ECONOMIC", "소비자물가·근원 CPI", ["bls", "fred_calendar"]),
    "PPI": ("ECONOMIC", "생산자물가·지원되는 근원 PPI", ["bls", "fred_calendar"]),
    "PCE": ("ECONOMIC", "PCE·근원 PCE", ["bea", "fred_calendar"]),
    "EMPLOYMENT": ("ECONOMIC", "고용보고서·실업률", ["bls", "fred_calendar"]),
    "GDP": ("ECONOMIC", "국내총생산", ["bea", "fred_calendar"]),
    "RETAIL_SALES": ("ECONOMIC", "소매판매", ["census", "fred_calendar"]),
    "INDUSTRIAL_PRODUCTION": ("ECONOMIC", "산업생산", ["fed_g17", "fred_calendar"]),
    "JOBLESS_CLAIMS": ("ECONOMIC", "실업수당 청구", ["dol", "fred_calendar"]),
    "FOMC_MEETING": ("MONETARY_POLICY", "FOMC 회의", ["fed"]),
    "FOMC_STATEMENT": ("MONETARY_POLICY", "FOMC 성명", ["fed"]),
    "FOMC_MINUTES": ("MONETARY_POLICY", "FOMC 의사록", ["fed"]),
    "FED_SPEECH": ("MONETARY_POLICY", "연준 공식 연설·행사", ["fed"]),
    "NDX_EARNINGS": ("EARNINGS", "주요 나스닥 기업 실적", ["earnings"]),
    "EIA_PETROLEUM": ("ENERGY", "원유·휘발유·정제유 통계", ["eia_petroleum"]),
    "EIA_STORAGE": ("ENERGY", "천연가스 저장", ["eia_storage"]),
    "OPEC_MEETING": ("ENERGY", "OPEC 공식 회의", ["opec"]),
    "OPEC_PLUS_MEETING": ("ENERGY", "OPEC+ 공식 회의", ["opec"]),
    "CFTC_COT": ("POSITIONING", "CFTC COT 발표", ["cftc_schedule"]),
    "FUTURES_LIFECYCLE": (
        "FUTURES_OPTIONS",
        "표준·마이크로 계약/옵션 만기·최초통지·최종거래·공식 롤 기간",
        ["cme_calendar"],
    ),
    "US_ELECTION": ("POLITICAL_FISCAL_POLICY", "미국 선거", ["us_elections"]),
    "LEGISLATION": ("POLITICAL_FISCAL_POLICY", "입법 절차", ["legislation"]),
    "LEGISLATIVE_VOTE": ("POLITICAL_FISCAL_POLICY", "의회 표결", ["legislation"]),
    "BUDGET_DEADLINE": ("POLITICAL_FISCAL_POLICY", "예산 기한", ["budget"]),
    "SHUTDOWN_DEADLINE": (
        "POLITICAL_FISCAL_POLICY",
        "연방정부 셧다운 기한",
        ["budget"],
    ),
    "DEBT_CEILING_DEADLINE": ("POLITICAL_FISCAL_POLICY", "부채한도 기한", ["treasury"]),
    "TREASURY_AUCTION": (
        "POLITICAL_FISCAL_POLICY",
        "미 재무부 국채 입찰",
        ["treasury"],
    ),
    "TREASURY_REFUNDING": (
        "POLITICAL_FISCAL_POLICY",
        "미 재무부 Quarterly Refunding",
        ["treasury"],
    ),
    "CONGRESSIONAL_SESSION": (
        "POLITICAL_FISCAL_POLICY",
        "미 의회 공식 본회의 일정",
        ["legislation"],
    ),
    "TARIFF_EFFECTIVE": (
        "POLITICAL_FISCAL_POLICY",
        "관세 발효",
        ["tariffs", "regulatory"],
    ),
    "SANCTION_EFFECTIVE": (
        "POLITICAL_FISCAL_POLICY",
        "제재 발효",
        ["sanctions", "regulatory"],
    ),
    "EXECUTIVE_EFFECTIVE": (
        "POLITICAL_FISCAL_POLICY",
        "행정명령 발효",
        ["executive", "regulatory"],
    ),
    "REGULATORY_EFFECTIVE": ("POLITICAL_FISCAL_POLICY", "규제 발효", ["regulatory"]),
    "CEASEFIRE": ("GEOPOLITICAL", "공식 휴전·합의 발효", ["geopolitical"]),
    "SUPPLY_DISRUPTION": (
        "GEOPOLITICAL",
        "공식 확인 공급 차질",
        ["supply_disruptions"],
    ),
    "OFFICIAL_GEOPOLITICAL": (
        "GEOPOLITICAL",
        "객관적으로 확인된 기타 지정학 사건",
        ["geopolitical"],
    ),
}
OFFICIAL_SOURCES = {
    "opec": ("OPEC/OPEC+ 공식 일정", "https://www.opec.org/press-releases.html"),
    "us_elections": (
        "FEC 미국 선거 일정",
        "https://www.fec.gov/introduction-campaign-finance/election-results-and-voting-information/",
    ),
    "legislation": ("미 의회 입법·표결·본회의 일정", "https://www.senate.gov/legislative/legislative_home.htm"),
    "budget": ("미 연방 예산·재정 기한", "https://www.whitehouse.gov/briefings-statements/"),
    "treasury": (
        "미 재무부 국채 입찰·환급·부채한도 일정",
        "https://www.treasurydirect.gov/auctions/upcoming/",
    ),
    "tariffs": (
        "USTR 관세 공식 공지",
        "https://ustr.gov/about-us/policy-offices/press-office/press-releases",
    ),
    "sanctions": ("OFAC 제재 공식 공지", "https://ofac.treasury.gov/recent-actions"),
    "executive": (
        "백악관 행정 조치",
        "https://www.whitehouse.gov/presidential-actions/",
    ),
    "regulatory": (
        "연방관보 규제 발효일",
        "https://www.federalregister.gov/api/v1/documents.json",
    ),
    "geopolitical": ("UN 공식 지정학·휴전 공지", "https://press.un.org/en"),
    "supply_disruptions": (
        "미 에너지부 공급 차질 공지",
        "https://www.energy.gov/ceser/energy-emergency-response",
    ),
}
# Publisher names and event dates are never mapped to bullish/bearish direction.

# Reuse the previously agreed registry as read-only metadata. Research eligibility
# and thresholds remain frozen; this calendar does not inherit model eligibility.
from pathlib import Path
import yaml

GOVERNED_REGISTRY_PATH = (
    Path(__file__).resolve().parents[2] / "config/part6_event_registry_v1.yaml"
)
GOVERNED_REGISTRY = yaml.safe_load(GOVERNED_REGISTRY_PATH.read_text(encoding="utf-8"))
FAMILY_ROUTES = {
    "MACRO": ("ECONOMIC", ["bls", "bea", "fred_calendar"]),
    "MONETARY_POLICY": ("MONETARY_POLICY", ["fed"]),
    "CORPORATE": ("EARNINGS", ["earnings"]),
    "ENERGY": (
        "ENERGY",
        ["eia_petroleum", "eia_storage", "opec", "supply_disruptions"],
    ),
    "POSITIONING": ("POSITIONING", ["cftc_schedule"]),
    "FUTURES_MARKET_STRUCTURE": ("FUTURES_OPTIONS", ["cme_calendar"]),
    "US_ELECTION": ("POLITICAL_FISCAL_POLICY", ["us_elections"]),
    "US_LEGISLATION": (
        "POLITICAL_FISCAL_POLICY",
        ["legislation", "regulatory", "executive"],
    ),
    "US_FISCAL": ("POLITICAL_FISCAL_POLICY", ["budget", "treasury"]),
    "US_TRADE_POLICY": ("POLITICAL_FISCAL_POLICY", ["tariffs", "regulatory"]),
    "US_SANCTIONS": ("POLITICAL_FISCAL_POLICY", ["sanctions", "regulatory"]),
    "EXECUTIVE_ACTION": ("POLITICAL_FISCAL_POLICY", ["executive", "regulatory"]),
    "US_REGULATION": ("POLITICAL_FISCAL_POLICY", ["regulatory"]),
    "GEOPOLITICAL_POLICY": ("GEOPOLITICAL", ["geopolitical", "supply_disruptions"]),
}
GOVERNED_LABELS = {
    "CORE_CPI": "근원 소비자물가",
    "CORE_PCE": "근원 PCE",
    "NFP": "비농업 고용",
    "UNEMPLOYMENT": "실업률",
    "AVERAGE_HOURLY_EARNINGS": "시간당 평균임금",
    "ISM_MANUFACTURING": "ISM 제조업",
    "ISM_SERVICES": "ISM 서비스업",
    "FOMC_DECISION": "FOMC 정책 결정",
    "FED_COMMUNICATION": "연준 공식 커뮤니케이션",
    "NDX_MAJOR_EARNINGS": "나스닥 주요 기업 실적",
    "EARNINGS_REVISION": "기업 실적 수정",
    "EIA_CRUDE": "EIA 원유 재고",
    "EIA_GASOLINE": "EIA 휘발유 재고",
    "EIA_DISTILLATES": "EIA 정제유 재고",
    "EIA_NATURAL_GAS_STORAGE": "EIA 천연가스 저장",
    "OPEC_OFFICIAL": "OPEC/OPEC+ 공식 일정",
    "LNG_OUTAGE": "공식 LNG 공급 중단",
    "CFTC_RELEASE": "CFTC 포지셔닝 발표",
    "FUTURES_EXPIRY": "선물 만기",
    "OPTIONS_EXPIRY": "옵션 만기",
    "FIRST_NOTICE": "최초 통지일",
    "LAST_TRADE": "최종 거래일",
    "ROLL_WINDOW": "공식 롤 기간",
    "ELECTION_SCHEDULED": "예정된 미국 선거",
    "ELECTION_RESULT": "공식 선거 결과",
    "CONGRESSIONAL_CONTROL_DETERMINATION": "의회 다수당 공식 결정",
    "BILL_INTRODUCED": "법안 발의",
    "COMMITTEE_HEARING": "위원회 청문회",
    "COMMITTEE_MARKUP": "위원회 법안 심사",
    "COMMITTEE_PASSED": "위원회 통과",
    "HOUSE_VOTE_SCHEDULED": "하원 표결 일정",
    "HOUSE_PASSED": "하원 통과",
    "SENATE_VOTE_SCHEDULED": "상원 표결 일정",
    "SENATE_PASSED": "상원 통과",
    "CONFERENCE": "양원 협의",
    "FINAL_PASSAGE": "최종 의결",
    "PRESIDENT_SIGNATURE": "대통령 서명",
    "VETO": "거부권 행사",
    "EFFECTIVE_DATE": "법률 발효일",
    "IMPLEMENTING_RULE": "법률 시행 규칙",
    "FEDERAL_BUDGET": "연방 예산",
    "CONTINUING_RESOLUTION": "임시 예산안",
    "FUNDING_DEADLINE": "재정 지출 기한",
    "SHUTDOWN_START": "정부 셧다운 시작",
    "SHUTDOWN_END": "정부 셧다운 종료",
    "DEBT_CEILING": "부채한도",
    "TREASURY_FUNDING_STRESS": "재무부 자금조달 공식 공지",
    "TAX_FISCAL_PACKAGE": "조세·재정 패키지",
    "TARIFF_ANNOUNCEMENT": "관세 공식 발표",
    "SECTION_301": "무역법 301조 조치",
    "SECTION_232": "무역확장법 232조 조치",
    "EXPORT_IMPORT_RESTRICTION": "수출입 제한",
    "TRADE_AGREEMENT": "무역협정",
    "TARIFF_ESCALATION": "관세 확대",
    "TARIFF_DEESCALATION": "관세 완화",
    "FINANCIAL_SANCTIONS": "금융 제재",
    "ENERGY_SANCTIONS": "에너지 제재",
    "COUNTRY_SECTOR_SANCTIONS": "국가·산업 제재",
    "SANCTIONS_EASING": "제재 완화",
    "EXECUTIVE_ORDER": "행정명령",
    "PRESIDENTIAL_MEMORANDUM": "대통령 각서",
    "PROCLAMATION": "대통령 포고",
    "EXECUTIVE_REGULATORY_ACTION": "행정부 규제 조치",
    "SEC": "SEC 공식 규제",
    "CFTC": "CFTC 공식 규제",
    "BANKING_REGULATOR": "은행 감독 규제",
    "DIGITAL_ASSET": "디지털자산 규제",
    "AI_SEMICONDUCTOR_TECHNOLOGY": "AI·반도체·기술 규제",
    "ENERGY_ENVIRONMENT": "에너지·환경 규제",
    "MILITARY_ESCALATION": "공식 확인 군사 긴장 확대",
    "PEACE_AGREEMENT": "공식 평화협정",
    "STRATEGIC_SANCTIONS": "공식 전략적 제재",
    "DIPLOMATIC_AGREEMENT": "공식 외교 합의",
}
for family in GOVERNED_REGISTRY["families"]:
    category, sources = FAMILY_ROUTES[family["event_family"]]
    for subtype in family["subtypes"]:
        if subtype not in TAXONOMY:
            TAXONOMY[subtype] = (category, GOVERNED_LABELS[subtype], list(sources))
# Explicitly unsupported ISM must never inherit FRED CPI coverage.
for subtype in ("ISM_MANUFACTURING", "ISM_SERVICES"):
    TAXONOMY[subtype] = ("ECONOMIC", GOVERNED_LABELS[subtype], ["ism"])
OFFICIAL_SOURCES["ism"] = (
    "ISM 공식 발표 일정",
    "https://www.ismworld.org/supply-management-news-and-reports/reports/rob-report-calendar/",
)

# Mapping is only for shared-release coverage, not inferred values or model features.
COVERAGE_ALIASES = {
    "CPI": {"CPIAUCSL"},
    "CORE_CPI": {"CPILFESL"},
    "PPI": {"PPIFIS"},
    "PCE": {"PCEPI"},
    "CORE_PCE": {"PCEPILFE"},
    "EMPLOYMENT": {"PAYEMS", "UNRATE"},
    "NFP": {"PAYEMS"},
    "UNEMPLOYMENT": {"UNRATE"},
    "AVERAGE_HOURLY_EARNINGS": {"PAYEMS"},
    "GDP": {"GDPC1"},
    "INDUSTRIAL_PRODUCTION": {"INDPRO"},
    "JOBLESS_CLAIMS": {"ICSA"},
    "EIA_PETROLEUM": {"EIA_WPSR"},
    "EIA_CRUDE": {"EIA_WPSR"},
    "EIA_GASOLINE": {"EIA_WPSR"},
    "EIA_DISTILLATES": {"EIA_WPSR"},
    "EIA_NATURAL_GAS_STORAGE": {"EIA_STORAGE"},
    "OPEC_OFFICIAL": {"OPEC_MEETING", "OPEC_PLUS_MEETING"},
    "CFTC_RELEASE": {"CFTC_COT"},
    "FOMC_DECISION": {"FOMC_STATEMENT"},
    "FED_COMMUNICATION": {"FED_SPEECH"},
}
