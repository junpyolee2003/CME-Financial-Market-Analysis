"""Official schedule adapters. No category-based time or price assumptions."""

from __future__ import annotations
import calendar
import csv
from datetime import date, datetime, time, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
from urllib.parse import urlencode, urljoin, urlparse
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo
from bs4 import BeautifulSoup
from pandas.tseries.holiday import USFederalHolidayCalendar
from services.calendar.service import normalize_event
from services.calendar.taxonomy import TAXONOMY, OFFICIAL_SOURCES

ALL_ASSETS = ["NQ", "GC", "SI", "CL", "NG"]
FED_G17_FEED_URL = "https://www.federalreserve.gov/feeds/g17.html"
ISM_REPORTS_URL = (
    "https://www.ismworld.org/supply-management-news-and-reports/reports/"
    "ism-pmi-reports/"
)
ISM_RELEASE_CALENDAR_URL = (
    "https://www.ismworld.org/supply-management-news-and-reports/reports/"
    "rob-report-calendar/"
)
BLS_YEARLY_SCHEDULE_URL = "https://www.bls.gov/schedule/{year}/home.htm"
ALPHA_VANTAGE_EARNINGS_URL = "https://www.alphavantage.co/query"
TREASURY_UPCOMING_AUCTIONS_URL = "https://www.treasurydirect.gov/auctions/upcoming/"
TREASURY_MARKETABLE_URL = (
    "https://home.treasury.gov/policy-issues/financing-the-government/"
    "treasury-marketable-and-non-marketable-securities"
)
TREASURY_DEBT_LIMIT_URL = (
    "https://home.treasury.gov/policy-issues/financial-markets-financial-institutions/"
    "and-fiscal-service/debt-limit"
)
WHITE_HOUSE_ACTIONS_URL = "https://www.whitehouse.gov/presidential-actions/"
WHITE_HOUSE_BRIEFINGS_URL = "https://www.whitehouse.gov/briefings-statements/"
SENATE_FLOOR_URL = "https://www.senate.gov/legislative/legislative_home.htm"
HOUSE_LEGISLATIVE_URL = "https://www.house.gov/legislative-activity"
FEDERAL_REGISTER_URL = "https://www.federalregister.gov/api/v1/documents.json"
CURRENT_NDX_UNIVERSE = (
    Path(__file__).resolve().parents[2]
    / "analysis/nq/results/part2/current_ndx_universe.csv"
)
MAJOR_ISSUER_IR = {
    "AAPL": ("APPLE INC", "https://www.apple.com/newsroom/topics/company-news/"),
    "MSFT": ("MICROSOFT CORP", "https://www.microsoft.com/en-us/investor/"),
    "GOOGL": ("ALPHABET INC", "https://abc.xyz/investor/"),
    "AMZN": ("AMAZON.COM INC", "https://ir.aboutamazon.com/events/default.aspx"),
    "META": ("META PLATFORMS INC", "https://investor.atmeta.com/investor-events/default.aspx?ShowEvents=FUTURE"),
    "NVDA": ("NVIDIA CORP", "https://investor.nvidia.com/events-and-presentations/default.aspx"),
    "TSLA": ("TESLA INC", "https://ir.tesla.com/press"),
    "CCEP": (
        "COCA-COLA EUROPACIFIC PARTNERS",
        "https://ir.cocacolaep.com/financial-calendar",
    ),
}
SOURCES = {
    "bls": ("BLS 공식 발표 일정", "https://www.bls.gov/schedule/news_release/bls.ics"),
    "bea": ("BEA 공식 발표 일정", "https://www.bea.gov/news/schedule"),
    "fed": (
        "연준 FOMC 일정",
        "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm",
    ),
    "census": (
        "Census 공식 일정",
        "https://www.census.gov/economic-indicators/calendar-listview.html",
    ),
    "fed_g17": (
        "연준 산업생산 일정",
        "https://www.federalreserve.gov/releases/g17/release_dates.htm",
    ),
    "dol": ("DOL 실업수당 일정", "https://www.dol.gov/newsroom/releases"),
    "eia_petroleum": (
        "EIA 원유·휘발유·정제유 일정",
        "https://www.eia.gov/petroleum/supply/weekly/schedule.php",
    ),
    "eia_storage": (
        "EIA 천연가스 저장 일정",
        "https://www.eia.gov/reports/upcoming.php",
    ),
    "cftc_schedule": (
        "CFTC COT 발표 일정",
        "https://www.cftc.gov/MarketReports/CommitmentsofTraders/ReleaseSchedule/index.htm",
    ),
    "fred_calendar": (
        "FRED 게시 발표 일정 · 날짜만",
        "https://api.stlouisfed.org/fred/release/dates",
    ),
    "earnings": (
        "기업 실적 일정 · Finnhub + Alpha Vantage + 공식 IR",
        "https://finnhub.io/api/v1/calendar/earnings",
    ),
    "cme_calendar": (
        "CME 계약·옵션 공식 일정",
        "https://www.cmegroup.com/tools-information/calendars/expiration-calendar.html",
    ),
    "policy_calendar": ("공식 정치·재정·정책 일정", None),
}
SOURCES.update(OFFICIAL_SOURCES)
# Runtime endpoint correction only. Taxonomy/source governance remains unchanged.
SOURCES["ism"] = (SOURCES["ism"][0], ISM_REPORTS_URL)
RELEASES = {
    9: [("RETAIL_SALES", "미국 소매판매")],
    10: [("CPIAUCSL", "미국 CPI"), ("CPILFESL", "미국 근원 CPI")],
    13: [("INDPRO", "미국 산업생산")],
    46: [("PPIFIS", "미국 생산자물가")],
    50: [("PAYEMS", "미국 비농업 고용"), ("UNRATE", "미국 실업률")],
    53: [("GDPC1", "미국 실질 GDP")],
    54: [("PCEPI", "미국 PCE 물가지수"), ("PCEPILFE", "미국 근원 PCE")],
    180: [("ICSA", "신규 실업수당 청구")],
}


def fetch(url, params=None):
    target = url + ("?" + urlencode(params) if params else "")
    with urlopen(
        Request(
            target,
            headers={
                "User-Agent": "CME-Research-Dashboard/1.0",
                "Accept": "text/html,text/calendar,application/json",
            },
        ),
        timeout=15,
    ) as response:
        body = response.read(8_000_000)
    return body.decode("utf-8-sig", errors="replace")


def event(
    source,
    subtype,
    title,
    day,
    *,
    category="ECONOMIC",
    hour=None,
    zone=None,
    assets=None,
    precision="DATE_ONLY",
    stage="RELEASE",
    **extra,
):
    stamp = (
        datetime.combine(
            date.fromisoformat(day), time(*hour), ZoneInfo(zone)
        ).isoformat()
        if hour is not None and zone
        else None
    )
    row = {
        "event_id": f"{source}:{subtype}:{day}:{stage}",
        "event_type": category,
        "event_subtype": subtype,
        "title_ko": title,
        "scheduled_date": day,
        "scheduled_at": stamp,
        "scheduled_time": stamp,
        "source_timezone": zone,
        "timezone": zone,
        "source": SOURCES[source][0],
        "source_id": source,
        "source_url": SOURCES[source][1],
        "source_identifier": f"{subtype}:{day}",
        "source_role": "OFFICIAL_PUBLISHED_SCHEDULE",
        "status": "SCHEDULED",
        "stage": stage,
        "verification_status": (
            "VERIFIED_FUTURE_SCHEDULE" if stamp else "DATE_ONLY_VERIFIED"
        ),
        "time_precision": "EXACT_TIME" if stamp else precision,
        "prior": None,
        "consensus": None,
        "actual": None,
        "revised": None,
        "surprise": None,
        "affected_assets": assets or ALL_ASSETS,
        "importance": "HIGH",
        "transmission": "확인된 발표 일정에 따른 관찰 맥락입니다. 방향을 확정하지 않습니다.",
        "chart_marker_status": "AVAILABLE_SCHEDULE_DATE",
        "scenario_link_status": "CONTEXT_ONLY",
        "part6_model_eligibility": "CONTEXT_ONLY",
        "historical_evidence": None,
        **extra,
    }
    return normalize_event(row)


def parse_cftc(text, source="cftc_schedule"):
    soup = BeautifulSoup(text, "html.parser")
    plain = soup.get_text(" ", strip=True)
    year = re.search(r"(20\d{2}) Release Schedule", plain)
    if not year or not re.search(r"3:30\s*p\.m\.\s*Eastern", plain, re.I):
        raise ValueError("CFTC_SCHEDULE_SCHEMA_CHANGED")
    rows = []
    for tr in soup.select("table tr"):
        cells = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
        if not cells or cells[0] not in list(calendar.month_name):
            continue
        month = list(calendar.month_name).index(cells[0])
        for cell in cells[1:]:
            match = re.fullmatch(r"(\d{1,2})\*?", cell)
            if match:
                day = date(int(year[1]), month, int(match[1])).isoformat()
                rows.append(
                    event(
                        source,
                        "CFTC_COT",
                        "CFTC 선물 포지셔닝 발표",
                        day,
                        category="POSITIONING",
                        hour=(15, 30),
                        zone="America/New_York",
                        schedule_note="공식 잠정 일정 · 공휴일 변경 반영",
                    )
                )
    return rows


def parse_eia_oil(text, today):
    soup = BeautifulSoup(text, "html.parser")
    plain = soup.get_text(" ", strip=True)
    if (
        not re.search(r"10:30.*?Wednesdays", plain, re.I)
        or "eastern" not in plain.lower()
    ):
        raise ValueError("EIA_RULE_NOT_VERIFIED")
    overrides = {}
    years = set()
    for tr in soup.select("table tr"):
        cells = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
        if len(cells) < 4:
            continue
        try:
            period = datetime.strptime(cells[0], "%B %d, %Y").date()
            release = datetime.strptime(cells[1], "%B %d, %Y").date()
        except ValueError:
            continue
        tm = re.search(r"(\d{1,2}):(\d{2})\s*([ap])", cells[3], re.I)
        if not tm:
            continue
        normal = period + timedelta(days=(2 - period.weekday()) % 7)
        hour = int(tm[1]) % 12 + (12 if tm[3].lower() == "p" else 0)
        overrides[normal] = (release, (hour, int(tm[2])))
        years.add(release.year)
    if today.year not in years:
        raise ValueError("EIA_HOLIDAY_SCHEDULE_YEAR_NOT_AVAILABLE")
    rows = []
    day = today
    while day.year == today.year:
        if day.weekday() == 2:
            release, hour = overrides.get(day, (day, (10, 30)))
            rows.append(
                event(
                    "eia_petroleum",
                    "EIA_WPSR",
                    "EIA 원유·휘발유·정제유 재고",
                    release.isoformat(),
                    category="ENERGY",
                    hour=hour,
                    zone="America/New_York",
                    assets=["CL"],
                    schedule_basis="OFFICIAL_WEEKLY_RULE_WITH_PUBLISHED_EXCEPTIONS",
                )
            )
        day += timedelta(days=1)
    return rows


def parse_eia_storage(text, today):
    plain = BeautifulSoup(text, "html.parser").get_text(" ", strip=True)
    if (
        not re.search(
            r"Weekly Natural Gas Storage Report Thursday at 10:30 a\.m\.", plain
        )
        or "eastern time" not in plain.lower()
    ):
        raise ValueError("EIA_STORAGE_RULE_NOT_VERIFIED")
    end = min(today + timedelta(days=90), date(today.year, 12, 31))
    holidays = USFederalHolidayCalendar().holidays(
        start=today - timedelta(days=7), end=end + timedelta(days=7)
    )
    excluded_weeks = {h.date() - timedelta(days=h.weekday()) for h in holidays}
    rows = []
    day = today
    while day <= end:
        if (
            day.weekday() == 3
            and day - timedelta(days=day.weekday()) not in excluded_weeks
        ):
            rows.append(
                event(
                    "eia_storage",
                    "EIA_STORAGE",
                    "EIA 천연가스 저장",
                    day.isoformat(),
                    category="ENERGY",
                    hour=(10, 30),
                    zone="America/New_York",
                    assets=["NG"],
                    schedule_basis="OFFICIAL_REGULAR_WEEKLY_RULE_HOLIDAY_WEEKS_EXCLUDED",
                    schedule_note="공휴일 주는 별도 예외 일정 미확인으로 제외 · 범위 불완전",
                )
            )
        day += timedelta(days=1)
    return rows


def parse_fred(raw, rid):
    rows = []
    for r in raw.get("release_dates", []):
        if int(r.get("release_id", rid)) != rid:
            continue
        day = date.fromisoformat(r["date"]).isoformat()
        for subtype, title in RELEASES[rid]:
            rows.append(
                event(
                    "fred_calendar",
                    subtype,
                    title,
                    day,
                    zone=None,
                    source_identifier=f"FRED_RELEASE:{rid}:{day}",
                    release_id=rid,
                    source_url=f"https://fred.stlouisfed.org/releases/calendar?rid={rid}",
                    source_role="FRED_PUBLISHED_RELEASE_DATES_NOT_ORIGIN_AGENCY_TIME",
                    schedule_note="FRED 게시 날짜 · 원 발표기관 시각 미확인 · 관련 지표는 공동 발표",
                )
            )
    return rows


def parse_bls_schedule(text):
    """Parse explicit BLS release rows and preserve publisher Eastern clock times."""
    soup = BeautifulSoup(text, "html.parser")
    page = soup.get_text(" ", strip=True)
    if not re.search(r"All times on calendar are Eastern Time", page, re.I):
        raise ValueError("BLS_EXPLICIT_TIMEZONE_NOT_VERIFIED")
    rows = []
    month_pattern = "|".join(calendar.month_name[1:])
    for node in soup.select("tr, li"):
        value = re.sub(r"\s+", " ", node.get_text(" ", strip=True)).strip()
        if not value:
            continue
        day_match = re.search(
            rf"\b(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),?\s+"
            rf"({month_pattern})\s+(\d{{1,2}}),?\s+(20\d{{2}})\b",
            value,
            re.I,
        )
        if not day_match:
            day_match = re.search(
                rf"\b({month_pattern})\s+(\d{{1,2}}),?\s+(20\d{{2}})\b",
                value,
                re.I,
            )
        tm = re.search(r"\b(\d{1,2}):(\d{2})\s*([AP])M\b", value, re.I)
        if not day_match or not tm:
            continue
        try:
            month = next(
                index
                for index, name in enumerate(calendar.month_name[1:], start=1)
                if name.lower() == day_match[1].lower()
            )
            release_day = date(int(day_match[3]), month, int(day_match[2]))
        except (StopIteration, ValueError):
            continue
        hour = int(tm[1]) % 12 + (12 if tm[3].upper() == "P" else 0)
        minute = int(tm[2])
        releases = []
        if re.search(r"Consumer Price Index", value, re.I):
            releases = [
                ("CPIAUCSL", "미국 CPI"),
                ("CPILFESL", "미국 근원 CPI"),
            ]
        elif re.search(r"Producer Price Index", value, re.I):
            releases = [("PPIFIS", "미국 생산자물가")]
        elif re.search(r"Employment Situation", value, re.I):
            releases = [
                ("PAYEMS", "미국 비농업 고용"),
                ("UNRATE", "미국 실업률"),
                ("AVERAGE_HOURLY_EARNINGS", "미국 시간당 평균임금"),
            ]
        else:
            continue
        for subtype, title in releases:
            rows.append(
                event(
                    "bls",
                    subtype,
                    title,
                    release_day.isoformat(),
                    hour=(hour, minute),
                    zone="America/New_York",
                    source_url=BLS_YEARLY_SCHEDULE_URL.format(year=release_day.year),
                    source_identifier=f"BLS:{subtype}:{release_day.isoformat()}",
                    schedule_basis="BLS_EXPLICIT_PUBLISHED_RELEASE_ROW",
                )
            )
    return _deduplicate_events(rows)


def parse_ics(text, source):
    """Unfold ICS; exact time requires UTC or a valid explicit TZID."""
    unfolded = re.sub(r"\r?\n[ \t]", "", text)
    rows = []
    for block in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", unfolded, re.S):
        start = re.search(r"^DTSTART([^:]*):([^\r\n]+)", block, re.M)
        summary = re.search(r"^SUMMARY:(.*)", block, re.M)
        uid = re.search(r"^UID:(.*)", block, re.M)
        status_match = re.search(r"^STATUS:(.*)", block, re.M)
        if not start or not summary:
            continue
        title = summary[1].strip()
        schedule_status = (status_match[1].strip().upper() if status_match else "SCHEDULED")
        if schedule_status == "CANCELED":
            schedule_status = "CANCELLED"
        match = classify_title(title)
        if not match and source != "policy_calendar":
            continue
        subtype, korean = match or ("OFFICIAL_POLICY", title)
        value = start[2].strip()
        day = datetime.strptime(value[:8], "%Y%m%d").date().isoformat()
        hour = None
        zone = None
        if len(value) >= 15:
            tz = re.search(r"TZID=([^;]+)", start[1])
            zone = "UTC" if value.endswith("Z") else tz[1] if tz else None
            if zone:
                try:
                    ZoneInfo(zone)
                    hour = (int(value[9:11]), int(value[11:13]))
                except (ValueError, KeyError):
                    zone = None
        rows.append(
            event(
                source,
                subtype,
                korean,
                day,
                hour=hour,
                zone=zone,
                category=(
                    "POLITICAL_FISCAL_POLICY"
                    if source == "policy_calendar"
                    else "ECONOMIC"
                ),
                status=schedule_status,
                source_identifier=(uid[1].strip() if uid else f"{subtype}:{day}"),
            )
        )
    return rows


def classify_title(title):
    for pattern, subtype, label in [
        ("consumer price", "CPIAUCSL", "미국 CPI · 근원 CPI"),
        ("producer price", "PPIFIS", "미국 생산자물가"),
        ("employment situation", "PAYEMS", "미국 고용보고서 · 실업률"),
        ("gross domestic product", "GDPC1", "미국 실질 GDP"),
        ("personal income", "PCEPI", "미국 PCE · 근원 PCE"),
        ("retail", "RETAIL_SALES", "미국 소매판매"),
        ("industrial production", "INDPRO", "미국 산업생산"),
        ("jobless|unemployment insurance", "ICSA", "신규 실업수당 청구"),
    ]:
        if re.search(pattern, title, re.I):
            return subtype, label
    return None


def parse_html_schedule(text, source):
    soup = BeautifulSoup(text, "html.parser")
    plain = soup.get_text(" ", strip=True)
    rows = []
    for tr in soup.select("tr"):
        value = tr.get_text(" ", strip=True)
        match = classify_title(value)
        if not match:
            continue
        found = re.search(
            r"([A-Z][a-z]+\s+\d{1,2},?\s+20\d{2})|(20\d{2}-\d{2}-\d{2})", value
        )
        if not found:
            continue
        try:
            day = (
                date.fromisoformat(found[2])
                if found[2]
                else datetime.strptime(found[1].replace(",", ""), "%B %d %Y").date()
            ).isoformat()
        except ValueError:
            continue
        tm = re.search(r"(\d{1,2}):(\d{2})\s*([AP])\.?M", value, re.I)
        zone = "America/New_York" if re.search("Eastern|ET\\b", plain) else None
        hour = (
            (int(tm[1]) % 12 + (12 if tm[3].upper() == "P" else 0), int(tm[2]))
            if tm and zone
            else None
        )
        rows.append(event(source, *match, day, hour=hour, zone=zone))
    return rows


def _date_from_value(value, year=None):
    """Parse an explicitly printed date. Never supply a month/day by inference."""
    value = re.sub(r"\s+", " ", value or "").strip()
    iso = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", value)
    if iso:
        try:
            return date.fromisoformat(iso[1])
        except ValueError:
            return None
    named = re.search(
        r"\b(" + "|".join(calendar.month_name[1:]) + r")\.?\s+(\d{1,2})(?:,?\s+(20\d{2}))?\b",
        value,
        re.I,
    )
    if not named or not (named[3] or year):
        return None
    try:
        month = next(
            i for i, name in enumerate(calendar.month_name) if name.lower() == named[1].lower()
        )
        return date(int(named[3] or year), month, int(named[2]))
    except (StopIteration, ValueError):
        return None


def _explicit_datetime(node, page_text="", fallback_year=None):
    """Return a publisher-provided day and optional zoned clock time."""
    values = []
    for item in node.select("time[datetime], [content]"):
        values.extend([item.get("datetime", ""), item.get("content", "")])
    values.append(node.get_text(" ", strip=True))
    day = None
    parsed = None
    for value in values:
        try:
            candidate = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            if candidate.year >= 2000:
                day, parsed = candidate.date(), candidate
                break
        except (ValueError, AttributeError):
            candidate_day = _date_from_value(value, fallback_year)
            if candidate_day:
                day = candidate_day
                break
    if day is None:
        return None, None, None
    explicit = " ".join(values)
    tm = re.search(r"\b(\d{1,2}):(\d{2})\s*([ap])\.?m\.?\b", explicit, re.I)
    zone = None
    if re.search(r"\b(?:Eastern|ET|EST|EDT)\b", explicit + " " + page_text, re.I):
        zone = "America/New_York"
    if parsed is not None and parsed.tzinfo is not None:
        # Preserve only the clock; event() gives the canonical publisher zone.
        tm_value = (parsed.hour, parsed.minute)
        zone = zone or "America/New_York"
    elif tm and zone:
        tm_value = (
            int(tm[1]) % 12 + (12 if tm[3].lower() == "p" else 0),
            int(tm[2]),
        )
    else:
        tm_value = None
    return day, tm_value, zone


def _explicit_year_context(node, page_text):
    for candidate in [node, *list(node.parents)[:4]]:
        years = re.findall(r"\b(20\d{2})\b", candidate.get_text(" ", strip=True))
        if len(set(years)) == 1:
            return int(years[0])
    previous = node.find_previous(string=re.compile(r"\b20\d{2}\b"))
    match = re.search(r"\b(20\d{2})\b", previous or "")
    if match:
        return int(match[1])
    years = set(re.findall(r"\b(20\d{2})\b", page_text))
    return int(next(iter(years))) if len(years) == 1 else None


def parse_fomc(text):
    soup = BeautifulSoup(text, "html.parser")
    rows = []
    # The Board has used both panel/fomc-meeting containers and flat BEM rows.
    for month_node in soup.select('[class*="fomc-meeting"][class*="month"]'):
        item = month_node.parent
        date_node = item.select_one('[class*="fomc-meeting"][class*="date"]')
        if not date_node:
            date_node = month_node.find_next('[class*="fomc-meeting"][class*="date"]')
        if not date_node:
            continue
        year = None
        for ancestor in [item, *list(item.parents)[:5]]:
            match = re.search(r"\b(20\d{2})\b", ancestor.get_text(" ", strip=True))
            if match:
                year = int(match[1])
                break
        if year is None:
            previous = month_node.find_previous(string=re.compile(r"\b20\d{2}\b"))
            match = re.search(r"\b(20\d{2})\b", previous or "")
            year = int(match[1]) if match else None
        month_text = month_node.get_text(" ", strip=True)
        try:
            month = next(
                i
                for i, name in enumerate(calendar.month_name[1:], start=1)
                if name.lower() in month_text.lower()
            )
        except StopIteration:
            continue
        if year is None:
            continue
        # Meeting ranges are explicit: e.g. "27-28" means both published days.
        for value in re.findall(r"\b\d{1,2}\b", date_node.get_text(" ", strip=True)):
            try:
                meeting_day = date(year, month, int(value)).isoformat()
            except ValueError:
                continue
            rows.append(
                event(
                    "fed",
                    "FOMC_MEETING",
                    "FOMC 회의",
                    meeting_day,
                    category="MONETARY_POLICY",
                    zone="America/New_York",
                    stage="MEETING",
                )
            )
    # Statement/minutes/speech dates are admitted only when explicit in dated rows.
    for tr in soup.select("tr"):
        value = tr.get_text(" ", strip=True)
        match = re.search(r"(20\d{2}-\d{2}-\d{2})", value)
        if match and re.search("minutes|statement|speech", value, re.I):
            subtype = (
                "FOMC_MINUTES"
                if "minutes" in value.lower()
                else "FOMC_STATEMENT" if "statement" in value.lower() else "FED_SPEECH"
            )
            rows.append(
                event(
                    "fed",
                    subtype,
                    {
                        "FOMC_MINUTES": "FOMC 의사록",
                        "FOMC_STATEMENT": "FOMC 성명",
                        "FED_SPEECH": "연준 공식 연설",
                    }[subtype],
                    match[1],
                    category="MONETARY_POLICY",
                    zone="America/New_York",
                )
            )
    # Some dated statement/minutes links encode the explicit Board release date.
    for link in soup.select("a[href]"):
        label = link.get_text(" ", strip=True)
        if not re.search(r"minutes|statement", label, re.I):
            continue
        context = link.parent.get_text(" ", strip=True) if link.parent else label
        release_day = _date_from_value(context)
        if release_day is None:
            compact = re.search(r"(20\d{2})(\d{2})(\d{2})", link.get("href", ""))
            if compact:
                try:
                    release_day = date(int(compact[1]), int(compact[2]), int(compact[3]))
                except ValueError:
                    pass
        if release_day:
            subtype = "FOMC_MINUTES" if "minutes" in label.lower() else "FOMC_STATEMENT"
            rows.append(
                event(
                    "fed",
                    subtype,
                    "FOMC 의사록" if subtype == "FOMC_MINUTES" else "FOMC 성명",
                    release_day.isoformat(),
                    category="MONETARY_POLICY",
                    zone="America/New_York",
                    source_identifier=link.get("href"),
                )
            )
    return _deduplicate_events(rows)


def _schedule_blocks(soup):
    selectors = (
        "tr", ".views-row", ".event", ".release", ".calendar-item", "article", "li"
    )
    blocks = []
    seen = set()
    for node in soup.select(", ".join(selectors)):
        value = node.get_text(" ", strip=True)
        if value and value not in seen:
            seen.add(value)
            blocks.append(node)
    return blocks


def parse_bea(text):
    soup = BeautifulSoup(text, "html.parser")
    page = soup.get_text(" ", strip=True)
    rows = []
    for node in _schedule_blocks(soup):
        value = node.get_text(" ", strip=True)
        if re.search(r"gross domestic product|\bGDP\b", value, re.I):
            subtype, title = "GDPC1", "미국 실질 GDP"
        elif re.search(r"personal income|personal consumption|\bPCE\b", value, re.I):
            subtype, title = "PCEPI", "미국 PCE · 근원 PCE"
        else:
            continue
        day, hour, zone = _explicit_datetime(node, page, _explicit_year_context(node, page))
        if day:
            rows.append(event("bea", subtype, title, day.isoformat(), hour=hour, zone=zone))
    return _deduplicate_events(rows)


def parse_g17(text):
    soup = BeautifulSoup(text, "html.parser")
    rows = []
    # The Board feed prints a yearly prose sentence. Dates are accepted only
    # from the clause after "published at ... on"; feed/article timestamps are
    # therefore never interpreted as G.17 release dates.
    schedule_pattern = re.compile(
        r"\bIn\s+(?P<year>20\d{2})\b"
        r"(?=.{0,600}?\bG\.?17\b)"
        r".{0,1000}?\bpublished\s+at\s+"
        r"(?P<hour>\d{1,2}):(?P<minute>\d{2})\s*(?P<ampm>[ap])\.?m\.?"
        r"(?:\s+(?:ET|Eastern(?:\s+Time)?))?\s+on\s+"
        r"(?P<dates>.*?)(?:\.(?=\s|$)|$)",
        re.I | re.S,
    )
    candidates = [
        node.get_text(" ", strip=True)
        for node in soup.find_all(["p", "li", "article", "description"])
    ]
    candidates.append(soup.get_text(" ", strip=True))
    for value in candidates:
        for schedule_match in schedule_pattern.finditer(value):
            year = int(schedule_match["year"])
            hour = int(schedule_match["hour"]) % 12 + (
                12 if schedule_match["ampm"].lower() == "p" else 0
            )
            minute = int(schedule_match["minute"])
            for match in re.finditer(
                r"\b("
                + "|".join(calendar.month_name[1:])
                + r")\s+(\d{1,2})(?:,?\s+(20\d{2}))?\b",
                schedule_match["dates"],
                re.I,
            ):
                try:
                    month = next(
                        index
                        for index, name in enumerate(calendar.month_name[1:], start=1)
                        if name.lower() == match[1].lower()
                    )
                    release_day = date(
                        int(match[3] or year), month, int(match[2])
                    )
                except (StopIteration, ValueError):
                    continue
                rows.append(
                    event(
                        "fed_g17",
                        "INDPRO",
                        "미국 산업생산",
                        release_day.isoformat(),
                        hour=(hour, minute),
                        zone="America/New_York",
                        schedule_basis=(
                            "FEDERAL_RESERVE_EXPLICIT_YEARLY_PROSE_SCHEDULE"
                        ),
                    )
                )
    return sorted(_deduplicate_events(rows), key=lambda row: row["scheduled_date"])


def official_ism_schedule_urls(text, base_url=ISM_REPORTS_URL):
    """Return only explicit calendar links/embeds hosted by official ISM domains."""
    soup = BeautifulSoup(text, "html.parser")
    urls = []
    for node in soup.select("a[href], iframe[src]"):
        raw = node.get("href") or node.get("src")
        if not raw:
            continue
        target = urljoin(base_url, raw)
        parsed = urlparse(target)
        host = (parsed.hostname or "").lower()
        if parsed.scheme != "https" or not (
            host == "ismworld.org" or host.endswith(".ismworld.org")
        ):
            continue

        visible_label = node.get_text(" ", strip=True)
        label = " ".join((visible_label, raw))
        semantic_calendar_link = bool(
            re.search(
                r"(?:PMI.{0,40}(?:release\s+date\s+)?calendar|"
                r"(?:release\s+date\s+)?calendar.{0,40}PMI)",
                label,
                re.I,
            )
        )
        # The current official PMI landing page labels the explicit dated
        # schedule link simply "View Calendar". Accept that terse label only
        # when its resolved target is the known ISM-owned release-calendar URL.
        current_view_calendar = (
            target.rstrip("/") == ISM_RELEASE_CALENDAR_URL.rstrip("/")
            and bool(re.fullmatch(r"\s*View\s+Calendar\s*", visible_label, re.I))
        )
        if not (semantic_calendar_link or current_view_calendar):
            continue
        if target != base_url and target not in urls:
            urls.append(target)
    return urls


def parse_ism(text):
    soup = BeautifulSoup(text, "html.parser")
    page = soup.get_text(" ", strip=True)
    # ISM decorates PMI with registered/trademark symbols in live HTML.
    # Strip presentation marks only; schedule dates/times remain publisher text.
    semantic_page = re.sub(r"[®™©]", "", page).replace("\xa0", " ")
    rows = []
    explicit_ten_et = bool(
        re.search(
            r"10:00\s*a\.?m\.?\s*\(?\s*(?:ET|EST|EDT|Eastern(?:\s+Time)?)\s*\)?",
            semantic_page,
            re.I,
        )
        and re.search(r"Manufacturing\s+PMI", semantic_page, re.I)
        and re.search(r"Services\s+PMI", semantic_page, re.I)
    )
    for table in soup.find_all("table"):
        table_rows = table.find_all("tr")
        header_at = None
        indexes = None
        for row_index, row in enumerate(table_rows):
            cells = [cell.get_text(" ", strip=True) for cell in row.find_all(["th", "td"])]
            lowered = [re.sub(r"\s+", " ", cell).lower() for cell in cells]
            try:
                month_index = next(i for i, cell in enumerate(lowered) if "month" in cell)
                manufacturing_index = next(
                    i
                    for i, cell in enumerate(lowered)
                    if "manufacturing" in cell and "pmi" in cell
                )
                services_index = next(
                    i for i, cell in enumerate(lowered) if "services" in cell and "pmi" in cell
                )
            except StopIteration:
                continue
            header_at = row_index
            indexes = (month_index, manufacturing_index, services_index)
            break
        if header_at is None or indexes is None:
            continue
        month_index, manufacturing_index, services_index = indexes
        table_year = _explicit_year_context(table, page)
        for row in table_rows[header_at + 1 :]:
            cells = [cell.get_text(" ", strip=True) for cell in row.find_all(["th", "td"])]
            if len(cells) <= max(indexes):
                continue
            month_cell = cells[month_index]
            try:
                month = next(
                    index
                    for index, name in enumerate(calendar.month_name[1:], start=1)
                    if re.search(rf"\b{re.escape(name)}\b", month_cell, re.I)
                )
            except StopIteration:
                continue
            row_year = re.search(r"\b(20\d{2})\b", month_cell)
            year = int(row_year[1]) if row_year else table_year
            if year is None:
                continue
            for cell_index, subtype, title in (
                (manufacturing_index, "ISM_MANUFACTURING", "ISM 제조업"),
                (services_index, "ISM_SERVICES", "ISM 서비스업"),
            ):
                day_match = re.search(r"\b(\d{1,2})\b", cells[cell_index])
                if not day_match:
                    continue
                try:
                    release_day = date(year, month, int(day_match[1]))
                except ValueError:
                    continue
                rows.append(
                    event(
                        "ism",
                        subtype,
                        title,
                        release_day.isoformat(),
                        hour=(10, 0) if explicit_ten_et else None,
                        zone="America/New_York" if explicit_ten_et else None,
                        schedule_basis="ISM_EXPLICIT_SEMANTIC_RELEASE_TABLE",
                    )
                )
    # Some live ISM responses flatten the published release table into
    # semantic text rather than literal <table>/<tr> markup. Admit only rows
    # that are explicitly printed as "Month YYYY <manufacturing day> <services day>"
    # under the publisher's release-date section; never calculate business days.
    if re.search(
        r"ISM\s+PMI.*Reports\s+Release\s+Dates", semantic_page, re.I
    ) and all(
        re.search(pattern, semantic_page, re.I)
        for pattern in (r"\bMonth\b", r"Manufacturing\s+PMI", r"Services\s+PMI")
    ):
        month_pattern = "|".join(calendar.month_name[1:])
        for match in re.finditer(
            rf"\b({month_pattern})\s+(20\d{{2}})\s+(\d{{1,2}})"
            rf"(?:\s*(?:\*+|\^\{{[^}}]*\}}))?\s+(\d{{1,2}})"
            rf"(?:\s*(?:\*+|\^\{{[^}}]*\}}))?",
            semantic_page,
            re.I,
        ):
            try:
                month = next(
                    index
                    for index, name in enumerate(calendar.month_name[1:], start=1)
                    if name.lower() == match[1].lower()
                )
                year = int(match[2])
                manufacturing_day = date(year, month, int(match[3]))
                services_day = date(year, month, int(match[4]))
            except (StopIteration, ValueError):
                continue
            for release_day, subtype, title in (
                (manufacturing_day, "ISM_MANUFACTURING", "ISM 제조업"),
                (services_day, "ISM_SERVICES", "ISM 서비스업"),
            ):
                rows.append(
                    event(
                        "ism",
                        subtype,
                        title,
                        release_day.isoformat(),
                        hour=(10, 0) if explicit_ten_et else None,
                        zone="America/New_York" if explicit_ten_et else None,
                        schedule_basis="ISM_EXPLICIT_PUBLISHED_RELEASE_TEXT",
                    )
                )
    return _deduplicate_events(rows)


def _deduplicate_events(rows):
    unique = {}
    for row in rows:
        unique[(row["source_id"], row["event_subtype"], row["scheduled_date"])] = row
    return list(unique.values())


def load_current_earnings_universe(path=CURRENT_NDX_UNIVERSE):
    """Load runtime current-only universe first; custom test paths remain isolated."""
    path = Path(path)
    records = None
    origin = None
    if path.resolve() == CURRENT_NDX_UNIVERSE.resolve():
        try:
            from services.runtime.universe import current_universe_payload
            payload = current_universe_payload()
            if payload.get("records"):
                records = payload["records"]
                origin = "RUNTIME_CURRENT_UNIVERSE" if payload.get("last_successful_update") else "TRACKED_CURRENT_DASHBOARD_FALLBACK"
        except Exception:
            records = None
    if records is None:
        if not path.is_file():
            raise ValueError("CURRENT_DASHBOARD_UNIVERSE_MISSING")
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            required={"ticker","company_name","source_role","historical_research_allowed","current_dashboard_allowed"}
            if not reader.fieldnames or not required.issubset(set(reader.fieldnames)):
                raise ValueError("CURRENT_DASHBOARD_UNIVERSE_SCHEMA_INVALID")
            records = list(reader)
        origin = "EXPLICIT_FILE"
    admitted = {}
    source_roles = set()
    for row in records:
        current_allowed = str(row.get("current_dashboard_allowed", True)).strip().lower()
        historical_allowed = str(row.get("historical_research_allowed", False)).strip().lower()
        if current_allowed not in {"true","1"}:
            continue
        if historical_allowed not in {"false","0","none",""}:
            raise ValueError("CURRENT_UNIVERSE_HISTORICAL_RESEARCH_FORBIDDEN")
        ticker = str(row.get("ticker", "")).strip().upper()
        if not ticker:
            continue
        admitted[ticker] = {
            "company_name": str(row.get("company_name") or ticker).strip(),
            "source_role": str(row.get("source_role") or "UNKNOWN").strip(),
        }
        source_roles.add(admitted[ticker]["source_role"])
    if not admitted:
        raise ValueError("CURRENT_DASHBOARD_UNIVERSE_EMPTY")
    return admitted, {
        "universe_security_count": len(admitted),
        "universe_source_role": next(iter(source_roles)) if len(source_roles)==1 else sorted(source_roles),
        "universe_historical_research_allowed": False,
        "universe_current_dashboard_allowed": True,
        "universe_path": origin,
    }


_MONTH_TOKEN = (
    r"Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|"
    r"Nov(?:ember)?|Dec(?:ember)?"
)


def _named_dates(value):
    rows = []
    patterns = [
        (
            rf"\b({_MONTH_TOKEN})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(20\d{{2}})\b",
            lambda match: (match[1], match[2], match[3]),
        ),
        (
            rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONTH_TOKEN})\.?\s+(20\d{{2}})\b",
            lambda match: (match[2], match[1], match[3]),
        ),
    ]
    for pattern, parts in patterns:
        for match in re.finditer(pattern, value or "", re.I):
            token, day_value, year_value = parts(match)
            token = token.rstrip(".")
            month = None
            for index, full in enumerate(calendar.month_name[1:], start=1):
                if full.lower().startswith(token[:3].lower()):
                    month = index
                    break
            if month is None:
                continue
            try:
                parsed = date(int(year_value), month, int(day_value))
            except ValueError:
                continue
            if parsed not in rows:
                rows.append(parsed)
    return rows


def _earnings_quarter_identity(value):
    text = value or ""
    match = re.search(r"\bQ([1-4])\s*(20\d{2})\b", text, re.I)
    if match:
        return int(match[2]), int(match[1])
    words = {"first": 1, "second": 2, "third": 3, "fourth": 4}
    match = re.search(
        r"\b(first|second|third|fourth)\s+quarter\s+(20\d{2})\b",
        text,
        re.I,
    )
    if match:
        return int(match[2]), words[match[1].lower()]
    return None, None


def official_ir_detail_urls(text, base_url, limit=12):
    """Return a small same-host set of likely earnings/result detail pages."""
    soup = BeautifulSoup(text, "html.parser")
    base = urlparse(base_url)
    scored = []
    seen = set()
    for anchor in soup.find_all("a", href=True):
        href = urljoin(base_url, anchor.get("href") or "")
        parsed = urlparse(href)
        if parsed.scheme not in {"http", "https"}:
            continue
        parsed_host = parsed.netloc.lower().removeprefix("www.")
        base_host = base.netloc.lower().removeprefix("www.")
        if parsed_host != base_host:
            continue
        normalized = href.split("#", 1)[0]
        if normalized in seen or normalized.rstrip("/") == base_url.rstrip("/"):
            continue
        seen.add(normalized)
        label = re.sub(r"\s+", " ", anchor.get_text(" ", strip=True)).strip()
        haystack = f"{label} {parsed.path}".lower()
        score = 0
        if re.search(r"earnings|financial.?results|quarterly.?results|results", haystack):
            score += 6
        if re.search(r"press.?release|investor.?news|event.?details|events.?and.?presentations", haystack):
            score += 3
        if re.search(r"quarter|q[1-4]|2026|2027", haystack):
            score += 1
        if score:
            scored.append((score, normalized))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [url for _, url in scored[:limit]]


def parse_issuer_earnings_ir(text, ticker, company_name, source_url):
    """Extract only explicit issuer-published earnings/result dates; never forecast."""
    soup = BeautifulSoup(text, "html.parser")
    rows = []
    seen_blocks = set()
    candidates = soup.select(
        "article, section, tr, li, [class*='event'], [class*='press-release'], [class*='news']"
    )
    candidates.append(soup)
    for node in candidates:
        value = re.sub(r"\s+", " ", node.get_text(" ", strip=True)).strip()
        if not value or value in seen_blocks or len(value) > 2200:
            continue
        seen_blocks.add(value)
        if not re.search(
            r"earnings|financial results|quarterly results|results conference call|earnings call|trading update",
            value,
            re.I,
        ):
            continue
        dates = []
        # Prefer the date in an explicit future-results sentence, not the article's
        # own publication date printed at the top of a press release.
        explicit = re.search(
            rf"(?:earnings|financial results|quarterly results).{{0,220}}?"
            rf"(?:will\s+(?:be\s+)?(?:released|announced|reported)|"
            rf"to\s+announce|conference\s+call).{{0,180}}?"
            rf"({_MONTH_TOKEN})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(20\d{{2}})",
            value,
            re.I,
        )
        if explicit:
            dates = _named_dates(" ".join(explicit.groups()))
        if not dates:
            dates = _named_dates(value)
        if not dates:
            continue
        fiscal_year, fiscal_quarter = _earnings_quarter_identity(value)
        precision = (
            "AMC"
            if re.search(r"after\s+(?:the\s+)?market\s+close|after\s+market\s+close", value, re.I)
            else "BMO"
            if re.search(r"before\s+(?:the\s+)?market\s+(?:open|opens)|before\s+market\s+open", value, re.I)
            else "TIME_UNKNOWN"
        )
        clock_pattern = (
            r"(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)"
            r"\s*(?:ET|EST|EDT|Eastern)"
        )
        # Webcast/Q&A clocks are not earnings-release clocks. Exact time is
        # admitted only when the issuer explicitly binds it to the result release.
        release_clock = re.search(
            rf"(?:"
            rf"(?:earnings|financial results|quarterly results).{{0,140}}?(?:released|announced|reported|posted|available)"
            rf"|financial release\s*:"
            rf").{{0,100}}?(?:at\s+)?{clock_pattern}",
            value,
            re.I,
        )
        exact_hour = None
        if precision == "TIME_UNKNOWN" and release_clock:
            hour = int(release_clock[1]) % 12
            if release_clock[3].lower().startswith("p"):
                hour += 12
            exact_hour = (hour, int(release_clock[2] or 0))

        call_clock = re.search(
            rf"(?:Q&A|webcast|conference\s+call|earnings\s+call).{{0,120}}?"
            rf"(?:at\s+)?{clock_pattern}",
            value,
            re.I,
        )
        conference_call_time_et = None
        if call_clock:
            call_hour = int(call_clock[1]) % 12
            if call_clock[3].lower().startswith("p"):
                call_hour += 12
            conference_call_time_et = (
                f"{call_hour:02d}:{int(call_clock[2] or 0):02d}"
            )
        for release_day in dates:
            item = event(
                "earnings",
                "NDX_EARNINGS",
                company_name + " 실적 발표",
                release_day.isoformat(),
                category="EARNINGS",
                assets=["NQ"],
                hour=exact_hour,
                zone="America/New_York",
                precision=precision,
                importance="HIGH",
                source_url=source_url,
                source_role="OFFICIAL_ISSUER_PUBLISHED_SCHEDULE",
                source_identifier=(
                    f"IR:{ticker}:{fiscal_year}:Q{fiscal_quarter}"
                    if fiscal_year and fiscal_quarter
                    else f"IR:{ticker}:{release_day.isoformat()}"
                ),
                ticker=ticker,
                company_name=company_name,
                fiscal_year=fiscal_year,
                fiscal_quarter=fiscal_quarter,
                schedule_basis="OFFICIAL_ISSUER_IR_EXPLICIT_DATE",
                conference_call_time_et=conference_call_time_et,
            )
            item["event_id"] = (
                f"earnings:NDX_EARNINGS:{release_day.isoformat()}:RELEASE:{ticker}:IR"
            )
            item["source"] = f"{company_name} 공식 IR"
            rows.append(item)
    return _deduplicate_events(rows)


def _earnings_company_key(item):
    ticker = str(item.get("ticker") or "").upper()
    return "ALPHABET" if ticker in {"GOOG", "GOOGL"} else ticker


def merge_earnings_sources(provider_rows, official_rows):
    """Merge multiple provider calendars; issuer IR wins conflicting dates.

    Provider-only dates stay visible as estimates so the calendar is complete,
    then automatically upgrade when an official issuer date appears.
    """
    official_by_company = {}
    for row in official_rows:
        official_by_company.setdefault(_earnings_company_key(row), []).append(row)

    filtered_provider = []
    for row in provider_rows:
        company = _earnings_company_key(row)
        official = official_by_company.get(company, [])
        if official and all(
            candidate.get("scheduled_date") != row.get("scheduled_date")
            for candidate in official
        ):
            continue
        filtered_provider.append(row)

    role_rank = {
        "OFFICIAL_ISSUER_PUBLISHED_SCHEDULE": 0,
        "THIRD_PARTY_PROVIDER_PUBLISHED_SCHEDULE": 1,
        "THIRD_PARTY_PROVIDER_ESTIMATED_SCHEDULE": 2,
    }
    merged = {}
    for row in filtered_provider + official_rows:
        company = _earnings_company_key(row)
        key = (company, row.get("scheduled_date"))
        prior = merged.get(key)
        if prior is None:
            merged[key] = dict(row)
            continue
        winner, loser = (row, prior) if role_rank.get(row.get("source_role"), 9) < role_rank.get(prior.get("source_role"), 9) else (prior, row)
        combined = dict(loser)
        combined.update({k: v for k, v in winner.items() if v is not None})
        refs = set(prior.get("source_references") or []) | set(row.get("source_references") or [])
        refs |= {prior.get("source_url") or "", row.get("source_url") or ""}
        combined["source_references"] = sorted(refs - {""})
        combined["provider_agreement_count"] = max(
            int(prior.get("provider_agreement_count") or 1),
            int(row.get("provider_agreement_count") or 1),
        ) + (0 if prior.get("source_url") == row.get("source_url") else 1)
        if winner.get("source_role") == "OFFICIAL_ISSUER_PUBLISHED_SCHEDULE":
            combined["schedule_confidence"] = "CONFIRMED"
            combined["verification_status"] = "VERIFIED_FUTURE_SCHEDULE"
        elif combined["provider_agreement_count"] >= 2:
            combined["schedule_confidence"] = "MULTI_PROVIDER_ESTIMATE"
            combined["verification_status"] = "MULTI_PROVIDER_ESTIMATED_SCHEDULE"
        merged[key] = combined
    return list(merged.values())

def parse_alpha_vantage_earnings_csv(text, universe_path=CURRENT_NDX_UNIVERSE):
    """Parse Alpha Vantage's full upcoming earnings CSV for the current dashboard universe.

    Alpha Vantage describes these as expected earnings dates. They are surfaced as
    provider estimates until an issuer IR or another confirmed publisher schedule
    supersedes them.
    """
    universe, universe_metadata = load_current_earnings_universe(universe_path)
    reader = csv.DictReader((text or "").splitlines())
    if not reader.fieldnames or "symbol" not in {name.strip() for name in reader.fieldnames}:
        raise ValueError("ALPHA_VANTAGE_EARNINGS_CSV_SCHEMA_INVALID")
    rows = []
    seen = set()
    for raw in reader:
        symbol = str(raw.get("symbol") or "").strip().upper()
        if symbol not in universe:
            continue
        day_value = (
            raw.get("reportDate")
            or raw.get("report_date")
            or raw.get("date")
            or raw.get("report_date_estimate")
        )
        if not day_value:
            continue
        try:
            release_day = date.fromisoformat(str(day_value)[:10]).isoformat()
        except ValueError:
            continue
        key = (symbol, release_day)
        if key in seen:
            continue
        seen.add(key)
        item = event(
            "earnings",
            "NDX_EARNINGS",
            universe[symbol]["company_name"] + " 실적 발표",
            release_day,
            category="EARNINGS",
            assets=["NQ"],
            zone="America/New_York",
            precision="TIME_UNKNOWN",
            importance="HIGH",
            source_role="THIRD_PARTY_PROVIDER_ESTIMATED_SCHEDULE",
            source_identifier=f"ALPHAVANTAGE:{symbol}:{release_day}",
            source_url=ALPHA_VANTAGE_EARNINGS_URL,
            ticker=symbol,
            company_name=universe[symbol]["company_name"],
            fiscal_period_end=raw.get("fiscalDateEnding") or raw.get("fiscal_date_ending"),
            provider_estimate_eps=raw.get("estimate"),
            schedule_confidence="ESTIMATED",
            schedule_basis="ALPHA_VANTAGE_EXPECTED_EARNINGS_CALENDAR",
            **universe_metadata,
        )
        item["source"] = "Alpha Vantage Earnings Calendar"
        item["verification_status"] = "PROVIDER_ESTIMATED_SCHEDULE"
        item["event_id"] = f"earnings:NDX_EARNINGS:{release_day}:RELEASE:{symbol}:AV"
        rows.append(item)
    return rows


def parse_earnings(raw, universe_path=CURRENT_NDX_UNIVERSE):
    universe, universe_metadata = load_current_earnings_universe(universe_path)
    candidates = []
    for r in raw.get("earningsCalendar", []):
        symbol = str(r.get("symbol") or "").strip().upper()
        if symbol not in universe or not r.get("date"):
            continue
        try:
            release_day = date.fromisoformat(str(r["date"])[:10]).isoformat()
        except ValueError:
            continue
        precision = {"bmo": "BMO", "amc": "AMC", "dmh": "DURING_SESSION"}.get(
            str(r.get("hour") or "").lower(), "TIME_UNKNOWN"
        )
        fiscal_year = r.get("year")
        fiscal_quarter = r.get("quarter")
        candidates.append((symbol, release_day, precision, fiscal_year, fiscal_quarter))
    precision_rank = {"BMO": 0, "DURING_SESSION": 1, "AMC": 2, "TIME_UNKNOWN": 3}
    unique = {}
    for symbol, release_day, precision, fiscal_year, fiscal_quarter in candidates:
        key = (symbol, release_day)
        candidate = (symbol, release_day, precision, fiscal_year, fiscal_quarter)
        prior = unique.get(key)
        if prior is None or precision_rank[precision] < precision_rank[prior[2]]:
            unique[key] = candidate
    matched_count = len({symbol for symbol, _, _, _, _ in unique.values()})
    event_count = len(unique)
    rows = []
    for symbol, release_day, precision, fiscal_year, fiscal_quarter in unique.values():
        item = event(
            "earnings",
            "NDX_EARNINGS",
            universe[symbol]["company_name"] + " 실적 발표",
            release_day,
            category="EARNINGS",
            assets=["NQ"],
            zone="America/New_York",
            precision=precision,
            importance="HIGH",
            source_role="THIRD_PARTY_PROVIDER_PUBLISHED_SCHEDULE",
            source_identifier=(
                f"FINNHUB:{symbol}:{fiscal_year}:Q{fiscal_quarter}"
                if fiscal_year and fiscal_quarter
                else f"FINNHUB:{symbol}:{release_day}"
            ),
            ticker=symbol,
            company_name=universe[symbol]["company_name"],
            fiscal_year=fiscal_year,
            fiscal_quarter=fiscal_quarter,
            matched_earnings_security_count=matched_count,
            future_earnings_event_count=event_count,
            **universe_metadata,
        )
        item["event_id"] = f"earnings:NDX_EARNINGS:{release_day}:RELEASE:{symbol}"
        rows.append(item)
    return rows



def _parse_named_calendar_date(value):
    for fmt in ("%A, %B %d, %Y", "%A, %b %d, %Y", "%B %d, %Y", "%b %d, %Y", "%d %B %Y", "%d %b %Y"):
        try:
            return datetime.strptime(value.strip().replace("Sept ", "Sep "), fmt).date()
        except ValueError:
            pass
    return None


def parse_treasury_auctions(text):
    """Parse announced/tentative Treasury auction tables without inventing auction times."""
    soup = BeautifulSoup(text or "", "html.parser")
    rows = []
    for table in soup.find_all("table"):
        headers = [
            re.sub(r"\s+", " ", cell.get_text(" ", strip=True)).strip()
            for cell in table.find_all("th")
        ]
        if not headers:
            first = table.find("tr")
            if first:
                headers = [
                    re.sub(r"\s+", " ", cell.get_text(" ", strip=True)).strip()
                    for cell in first.find_all(["th", "td"])
                ]
        header_text = " | ".join(headers)
        if "Auction Date" not in header_text:
            continue
        for tr in table.find_all("tr"):
            cells = [
                re.sub(r"\s+", " ", cell.get_text(" ", strip=True)).strip()
                for cell in tr.find_all(["td", "th"])
            ]
            if len(cells) < 4 or "Auction Date" in cells:
                continue
            security = cells[0].upper()
            if not re.search(r"\b(?:NOTE|BOND|TIPS|FRN|BILL)\b", security):
                continue
            auction_day = None
            announcement_day = None
            settlement_day = None
            for cell in cells:
                parsed = _parse_named_calendar_date(cell)
                if not parsed:
                    continue
                if announcement_day is None:
                    announcement_day = parsed
                elif auction_day is None:
                    auction_day = parsed
                elif settlement_day is None:
                    settlement_day = parsed
                    break
            if not auction_day:
                continue
            item = event(
                "treasury",
                "TREASURY_AUCTION",
                f"미 재무부 {security} 입찰",
                auction_day.isoformat(),
                category="POLITICAL_FISCAL_POLICY",
                precision="DATE_ONLY",
                assets=ALL_ASSETS,
                source_url=TREASURY_UPCOMING_AUCTIONS_URL,
                source_identifier=(
                    f"TREASURY_AUCTION:{security}:{announcement_day.isoformat()}"
                    if announcement_day
                    else f"TREASURY_AUCTION:{security}:{auction_day.isoformat()}"
                ),
                schedule_basis="TREASURY_OFFICIAL_PUBLISHED_AUCTION_TABLE",
                security_type=security,
                announcement_date=announcement_day.isoformat() if announcement_day else None,
                settlement_date=settlement_day.isoformat() if settlement_day else None,
            )
            rows.append(item)
    return _deduplicate_events(rows)


def parse_treasury_refunding(text):
    """Extract explicitly announced future Quarterly Refunding dates."""
    plain = BeautifulSoup(text or "", "html.parser").get_text(" ", strip=True)
    rows = []
    pattern = re.compile(
        r"next\s+quarterly\s+refunding\s+announcement\s+will\s+take\s+place\s+on\s+"
        r"((?:Monday|Tuesday|Wednesday|Thursday|Friday),?\s+"
        r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
        r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|"
        r"Dec(?:ember)?)\s+\d{1,2},\s+20\d{2})",
        re.I,
    )
    for match in pattern.finditer(plain):
        day = _parse_named_calendar_date(match[1])
        if not day:
            continue
        rows.append(
            event(
                "treasury",
                "TREASURY_REFUNDING",
                "미 재무부 Quarterly Refunding 발표",
                day.isoformat(),
                category="POLITICAL_FISCAL_POLICY",
                precision="DATE_ONLY",
                assets=ALL_ASSETS,
                source_identifier=f"TREASURY_REFUNDING:{day.isoformat()}",
                schedule_basis="TREASURY_EXPLICIT_NEXT_QUARTERLY_REFUNDING_DATE",
            )
        )
    return rows


def parse_treasury_debt_limit(text):
    """Extract only explicit Treasury debt-limit dates; never infer an X-date."""
    plain = BeautifulSoup(text or "", "html.parser").get_text(" ", strip=True)
    rows = []
    for sentence in _policy_sentences(plain):
        if not re.search(r"debt limit|extraordinary measures|cash and extraordinary measures", sentence, re.I):
            continue
        if not re.search(r"\b(?:by|through|until|on|begin|start|exhaust|reach)\b", sentence, re.I):
            continue
        for day in _named_dates(sentence):
            rows.append(
                event(
                    "treasury",
                    "DEBT_CEILING_DEADLINE",
                    "미 재무부 부채한도 공식 기한",
                    day.isoformat(),
                    category="POLITICAL_FISCAL_POLICY",
                    precision="DATE_ONLY",
                    assets=ALL_ASSETS,
                    source_url=TREASURY_DEBT_LIMIT_URL,
                    source_identifier=f"TREASURY_DEBT_LIMIT:{day.isoformat()}",
                    schedule_basis="TREASURY_EXPLICIT_DEBT_LIMIT_DATE",
                )
            )
    return _deduplicate_events(rows)


def parse_congress_floor(text, chamber):
    """Parse explicit House/Senate future floor session or vote dates/times."""
    plain = BeautifulSoup(text or "", "html.parser").get_text(" ", strip=True)
    rows = []
    date_pattern = re.compile(
        r"((?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),?\s+"
        r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
        r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|"
        r"Dec(?:ember)?)\.?\s+\d{1,2},\s+20\d{2})",
        re.I,
    )
    for match in date_pattern.finditer(plain):
        day = _parse_named_calendar_date(match[1].replace(".", ""))
        if not day:
            continue
        window = plain[match.end(): match.end() + 500]
        if not re.search(r"\b(?:convene|session|vote|votes|voting|floor)\b", window, re.I):
            continue
        tm = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\.?\b", window, re.I)
        hour = None
        if tm:
            h = int(tm[1]) % 12 + (12 if tm[3].lower() == "p" else 0)
            hour = (h, int(tm[2] or 0))
        vote = bool(re.search(r"\b(?:vote|votes|voting)\b", window, re.I))
        subtype = (
            "SENATE_VOTE_SCHEDULED"
            if vote and chamber == "senate"
            else "HOUSE_VOTE_SCHEDULED"
            if vote
            else "CONGRESSIONAL_SESSION"
        )
        title = (
            f"미 {'상원' if chamber == 'senate' else '하원'} 표결 일정"
            if vote
            else f"미 {'상원' if chamber == 'senate' else '하원'} 본회의 일정"
        )
        rows.append(
            event(
                "legislation",
                subtype,
                title,
                day.isoformat(),
                category="POLITICAL_FISCAL_POLICY",
                hour=hour,
                zone="America/New_York" if hour else None,
                precision="DATE_ONLY" if not hour else "EXACT_TIME",
                assets=ALL_ASSETS,
                source_url=SENATE_FLOOR_URL if chamber == "senate" else HOUSE_LEGISLATIVE_URL,
                source_identifier=f"{chamber.upper()}:{subtype}:{day.isoformat()}",
                schedule_basis="OFFICIAL_CONGRESSIONAL_FLOOR_SCHEDULE",
            )
        )
    return _deduplicate_events(rows)


def official_policy_detail_urls(text, base_url, keywords=(), limit=24):
    """Follow only same-host official detail links likely to contain policy dates."""
    soup = BeautifulSoup(text or "", "html.parser")
    base = urlparse(base_url)
    scored = []
    seen = set()
    for anchor in soup.find_all("a", href=True):
        href = urljoin(base_url, anchor.get("href") or "")
        parsed = urlparse(href)
        if parsed.scheme not in {"http", "https"}:
            continue
        parsed_host = parsed.netloc.lower().removeprefix("www.")
        base_host = base.netloc.lower().removeprefix("www.")
        if parsed_host != base_host:
            continue
        normalized = href.split("#", 1)[0]
        if normalized in seen or normalized.rstrip("/") == base_url.rstrip("/"):
            continue
        seen.add(normalized)
        label = re.sub(r"\s+", " ", anchor.get_text(" ", strip=True)).strip()
        haystack = f"{label} {parsed.path}".lower()
        score = sum(4 for keyword in keywords if keyword.lower() in haystack)
        if re.search(r"press|release|action|order|memorandum|proclamation|sanction|tariff|meeting|statement", haystack):
            score += 2
        if re.search(r"2026|2027", haystack):
            score += 1
        if score:
            scored.append((score, normalized))
    scored.sort(key=lambda row: (-row[0], row[1]))
    return [url for _, url in scored[:limit]]



def _policy_sentences(value):
    normalized = re.sub(r"\ba\.m\.", "am", value or "", flags=re.I)
    normalized = re.sub(r"\bp\.m\.", "pm", normalized, flags=re.I)
    return re.split(r"(?<=[.!?])\s+", normalized)


def _explicit_eastern_hour(value):
    match = re.search(
        r"\b(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)\s*(?:ET|EST|EDT|Eastern(?:\s+Time)?)\b",
        value or "",
        re.I,
    )
    if not match:
        return None
    hour = int(match[1]) % 12 + (12 if match[3].lower().startswith("p") else 0)
    return (hour, int(match[2] or 0))


def parse_official_policy_announcement(text, source, source_url):
    """Use publisher metadata for same-day policy announcements; never infer future dates."""
    soup = BeautifulSoup(text or "", "html.parser")
    title_node = soup.find("h1")
    title = re.sub(r"\s+", " ", title_node.get_text(" ", strip=True)).strip() if title_node else ""
    keyword_map = {
        "executive": r"executive order|memorandum|proclamation|presidential",
        "tariffs": r"tariff|section 301|section 232|trade",
        "sanctions": r"sanction|ofac|general license",
        "geopolitical": r"ceasefire|peace|agreement|summit|diplomatic",
    }
    if not title or not re.search(keyword_map.get(source, r"policy"), title, re.I):
        return []
    published = None
    for node in soup.find_all("time"):
        candidate = node.get("datetime") or node.get_text(" ", strip=True)
        if not candidate:
            continue
        try:
            published = datetime.fromisoformat(str(candidate).replace("Z", "+00:00")).date()
            break
        except ValueError:
            parsed = _parse_named_calendar_date(str(candidate))
            if parsed:
                published = parsed
                break
    if published is None:
        meta = soup.find("meta", attrs={"property": "article:published_time"})
        if meta and meta.get("content"):
            try:
                published = datetime.fromisoformat(meta["content"].replace("Z", "+00:00")).date()
            except ValueError:
                published = None
    if published is None:
        return []
    subtype = _explicit_policy_subtype(source, title)
    category = "GEOPOLITICAL" if source == "geopolitical" else "POLITICAL_FISCAL_POLICY"
    page_id = hashlib.sha256(source_url.encode()).hexdigest()[:12]
    item = event(
        source,
        subtype,
        title,
        published.isoformat(),
        category=category,
        precision="DATE_ONLY",
        stage="ANNOUNCEMENT",
        assets=ALL_ASSETS,
        source_url=source_url,
        source_identifier=f"{source.upper()}:{subtype}:{page_id}:ANNOUNCEMENT",
        schedule_basis="OFFICIAL_PUBLISHER_ANNOUNCEMENT_TIMESTAMP",
    )
    return [item]


def _explicit_policy_subtype(source, sentence):
    value = sentence.lower()
    if source == "executive":
        if "executive order" in value:
            return "EXECUTIVE_ORDER"
        if "memorandum" in value:
            return "PRESIDENTIAL_MEMORANDUM"
        if "proclamation" in value:
            return "PROCLAMATION"
        return "EXECUTIVE_EFFECTIVE"
    if source == "tariffs":
        if "section 301" in value:
            return "SECTION_301"
        if "section 232" in value:
            return "SECTION_232"
        return "TARIFF_EFFECTIVE"
    if source == "sanctions":
        return "SANCTIONS_EASING" if re.search(r"expire|expiration|terminate|easing", value) else "SANCTION_EFFECTIVE"
    if source == "geopolitical":
        return "CEASEFIRE" if "ceasefire" in value else "OFFICIAL_GEOPOLITICAL"
    return "REGULATORY_EFFECTIVE"


def parse_explicit_policy_dates(text, source, source_url):
    """Extract explicit future-policy dates from official detail pages only."""
    plain = BeautifulSoup(text or "", "html.parser").get_text(" ", strip=True)
    rows = []
    source_keywords = {
        "executive": r"executive order|presidential memorandum|proclamation|presidential action",
        "tariffs": r"tariff|duty|section 301|section 232|trade action",
        "sanctions": r"sanction|general license|ofac|blocked property",
        "geopolitical": r"ceasefire|peace agreement|diplomatic agreement|summit|meeting",
    }
    required = source_keywords.get(source, r"policy|rule|action")
    trigger_pattern = (
        r"\b(?:effective|takes effect|take effect|shall take effect|beginning|"
        r"starting|will begin|will meet|scheduled for|expires|valid through|"
        r"enters into force|enter into force)\b"
    )
    for sentence in _policy_sentences(plain):
        if not re.search(required, sentence, re.I):
            continue
        trigger = re.search(trigger_pattern, sentence, re.I)
        if not trigger:
            continue
        # Only dates on/after the operative phrase are schedule dates. A press
        # release publication date printed earlier in the same HTML block must
        # never be admitted as an effective date.
        operative_text = sentence[trigger.start():]
        for day in _named_dates(operative_text):
            subtype = _explicit_policy_subtype(source, sentence)
            category = "GEOPOLITICAL" if source == "geopolitical" else "POLITICAL_FISCAL_POLICY"
            page_id = hashlib.sha256(source_url.encode()).hexdigest()[:12]
            schedule_status = (
                "CANCELLED"
                if re.search(r"cancelled|canceled", sentence, re.I)
                else "POSTPONED"
                if re.search(r"postponed|delayed", sentence, re.I)
                else "SCHEDULED"
            )
            exact_hour = _explicit_eastern_hour(sentence)
            rows.append(
                event(
                    source,
                    subtype,
                    TAXONOMY.get(subtype, (category, "공식 정책 일정", []))[1],
                    day.isoformat(),
                    category=category,
                    hour=exact_hour,
                    zone="America/New_York" if exact_hour else None,
                    precision="DATE_ONLY" if not exact_hour else "EXACT_TIME",
                    assets=ALL_ASSETS,
                    source_url=source_url,
                    source_identifier=f"{source.upper()}:{subtype}:{page_id}",
                    status=schedule_status,
                    schedule_basis="OFFICIAL_DETAIL_EXPLICIT_FUTURE_DATE",
                    schedule_note=sentence[:500],
                )
            )
    return _deduplicate_events(rows)


def parse_budget_deadlines(text, source_url):
    plain = BeautifulSoup(text or "", "html.parser").get_text(" ", strip=True)
    rows = []
    for sentence in _policy_sentences(plain):
        if not re.search(r"appropriation|continuing resolution|continuing appropriations|funding", sentence, re.I):
            continue
        if not re.search(r"\b(?:through|until|expires|expiration|funded through)\b", sentence, re.I):
            continue
        for day in _named_dates(sentence):
            rows.append(
                event(
                    "budget",
                    "BUDGET_DEADLINE",
                    "미 연방정부 예산·재정 기한",
                    day.isoformat(),
                    category="POLITICAL_FISCAL_POLICY",
                    precision="DATE_ONLY",
                    assets=ALL_ASSETS,
                    source_url=source_url,
                    source_identifier=f"US_BUDGET_DEADLINE:{day.isoformat()}",
                    schedule_basis="OFFICIAL_APPROPRIATIONS_EXPLICIT_THROUGH_DATE",
                    schedule_note=sentence[:500],
                )
            )
    return _deduplicate_events(rows)


def parse_opec_future_dates(text, source_url):
    plain = BeautifulSoup(text or "", "html.parser").get_text(" ", strip=True)
    rows = []
    page_is_plus = bool(
        re.search(
            r"OPEC\+|non-OPEC|Declaration of Cooperation|\bDoC\b",
            plain,
            re.I,
        )
    )
    patterns = [
        r"(?:next meeting|meeting is to be held|will meet|will be held).{0,120}",
        r"(?:Ministerial Meeting|JMMC).{0,160}(?:scheduled|held|meet).{0,80}",
    ]
    for sentence in _policy_sentences(plain):
        if not any(re.search(pattern, sentence, re.I) for pattern in patterns):
            continue
        for day in _named_dates(sentence):
            plus = page_is_plus or bool(re.search(r"OPEC\+|non-OPEC|Declaration of Cooperation|\bDoC\b", sentence, re.I))
            subtype = "OPEC_PLUS_MEETING" if plus else "OPEC_MEETING"
            rows.append(
                event(
                    "opec",
                    subtype,
                    "OPEC+ 공식 회의" if plus else "OPEC 공식 회의",
                    day.isoformat(),
                    category="ENERGY",
                    precision="DATE_ONLY",
                    assets=["CL"],
                    source_url=source_url,
                    source_identifier=f"OPEC:{subtype}:{day.isoformat()}",
                    schedule_basis="OPEC_EXPLICIT_NEXT_MEETING_DATE",
                    schedule_note=sentence[:500],
                )
            )
    return _deduplicate_events(rows)


def _market_relevant_regulatory_result(row):
    if row.get("significant") is True:
        return True
    title = str(row.get("title") or "").lower()
    return bool(
        re.search(
            r"tariff|trade|export|import|sanction|bank|capital|securit|derivative|"
            r"commodity|crypto|digital asset|artificial intelligence|semiconductor|"
            r"energy|oil|gas|treasury|financial market|investment",
            title,
        )
    )


def parse_cme(text):
    """Admit only explicitly dated structured official product calendar rows."""
    soup = BeautifulSoup(text, "html.parser")
    candidates = []
    try:
        candidates = json.loads(text).get("events", [])
    except (ValueError, AttributeError):
        for node in soup.select('script[type="application/ld+json"]'):
            try:
                item = json.loads(node.string or "{}")
                candidates.extend(item if isinstance(item, list) else [item])
            except ValueError:
                pass
    rows = []
    roots = {
        "NQ": "NQ",
        "MNQ": "NQ",
        "GC": "GC",
        "MGC": "GC",
        "SI": "SI",
        "SIL": "SI",
        "CL": "CL",
        "MCL": "CL",
        "NG": "NG",
        "MNG": "NG",
    }
    types = {
        "EXPIRATION": "계약 만기",
        "OPTIONS_EXPIRATION": "옵션 만기",
        "FIRST_NOTICE": "최초 통지일",
        "LAST_TRADE": "최종 거래일",
        "ROLL_WINDOW": "공식 롤 기간",
    }
    for r in candidates:
        symbol = r.get("product_symbol")
        kind = r.get("event_type")
        day = r.get("date") or r.get("startDate")
        if symbol not in roots or kind not in types or not day:
            continue
        day = date.fromisoformat(day[:10]).isoformat()
        rows.append(
            event(
                "cme_calendar",
                f'{symbol}_{kind}_{r.get("contract","")}',
                f"{symbol} {types[kind]}",
                day,
                category="FUTURES_OPTIONS",
                assets=[roots[symbol]],
                stage=kind,
                contract=r.get("contract"),
                zone=r.get("source_timezone"),
            )
        )
    return rows


def parse_fec_elections(text):
    """Admit only explicitly printed FEC future federal general-election dates."""
    plain = BeautifulSoup(text, "html.parser").get_text(" ", strip=True)
    rows = []
    pattern = re.compile(
        r"\b(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),?\s+"
        r"(" + "|".join(calendar.month_name[1:]) + r")\s+(\d{1,2}),\s+(20\d{2})"
        r",?\s+is\s+the\s+next\s+regularly\s+scheduled\s+federal\s+General\s+Election\s+date",
        re.I,
    )
    for match in pattern.finditer(plain):
        try:
            month = next(
                index
                for index, name in enumerate(calendar.month_name[1:], start=1)
                if name.lower() == match[1].lower()
            )
            election_day = date(int(match[3]), month, int(match[2]))
        except (StopIteration, ValueError):
            continue
        rows.append(
            event(
                "us_elections",
                "US_ELECTION",
                "미국 연방 총선·중간선거",
                election_day.isoformat(),
                category="POLITICAL_FISCAL_POLICY",
                precision="DATE_ONLY",
                source_identifier=f"FEC:FEDERAL_GENERAL:{election_day.year}",
                schedule_basis="FEC_EXPLICIT_REGULARLY_SCHEDULED_FEDERAL_GENERAL_ELECTION",
                schedule_note="연방 총선일 · 주별 예비선거·결선 일정은 별도이며 변경 가능",
            )
        )
    return rows


def _official_schedule_status(value):
    raw = str(value or "SCHEDULED").strip().upper().replace("-", "_").replace(" ", "_")
    return {
        "CANCELED": "CANCELLED",
        "CANCELLED": "CANCELLED",
        "POSTPONED": "POSTPONED",
        "RESCHEDULED": "RESCHEDULED",
        "SCHEDULED": "SCHEDULED",
        "CONFIRMED": "SCHEDULED",
    }.get(raw, "SCHEDULED")


def parse_official_structured(text, source):
    """Use explicit scheduled/effective fields, never a publication date as an event date.
    Accept structured publisher calendar entries; unexpected HTML fails closed.
    """
    try:
        raw = json.loads(text)
    except ValueError:
        raw = {"events": []}
        for node in BeautifulSoup(text, "html.parser").select(
            'script[type="application/ld+json"]'
        ):
            try:
                item = json.loads(node.string or "{}")
            except ValueError:
                continue
            raw["events"].extend(item if isinstance(item, list) else [item])
    rows = []
    candidates = raw.get("events", []) if isinstance(raw, dict) else raw
    # Federal Register provides an explicit effective_on independent of publication_date.
    if source == "regulatory" and isinstance(raw, dict) and "results" in raw:
        candidates = [
            {
                "event_subtype": "REGULATORY_EFFECTIVE",
                "scheduled_date": r.get("effective_on"),
                "title": r.get("title"),
                "announced_at": r.get("publication_date"),
                "source_url": r.get("html_url"),
                "source_identifier": r.get("document_number"),
                "stage": "EFFECTIVE",
            }
            for r in raw.get("results", [])
            if r.get("effective_on") and _market_relevant_regulatory_result(r)
        ]
    for r in candidates:
        subtype = r.get("event_subtype")
        if subtype not in TAXONOMY or source not in TAXONOMY[subtype][2]:
            continue
        scheduled = (
            r.get("scheduled_at")
            or r.get("effective_at")
            or r.get("scheduled_date")
            or r.get("startDate")
        )
        if not scheduled:
            continue
        try:
            day = date.fromisoformat(scheduled[:10]).isoformat()
        except ValueError:
            continue
        category, label, _ = TAXONOMY[subtype]
        timestamp = None
        if len(scheduled) > 10:
            try:
                dt = datetime.fromisoformat(scheduled.replace("Z", "+00:00"))
                if dt.tzinfo is not None:
                    timestamp = dt.isoformat()
            except ValueError:
                pass
        item = event(
            source,
            subtype,
            r.get("title") or label,
            day,
            category=category,
            zone=r.get("source_timezone"),
            stage=r.get("stage", "EFFECTIVE" if r.get("effective_at") else "SCHEDULED"),
            announced_at=r.get("announced_at"),
            effective_at=r.get("effective_at"),
            result_available_at=r.get("result_available_at"),
            status=_official_schedule_status(r.get("status")),
            scheduled_at=timestamp,
            scheduled_time=timestamp,
            source_identifier=r.get(
                "source_identifier", f'{source}:{subtype}:{day}:{r.get("title",label)}'
            ),
            source_url=r.get("source_url") or SOURCES[source][1],
        )
        if timestamp:
            item["verification_status"] = "VERIFIED_FUTURE_SCHEDULE"
        item["event_id"] += (
            ":"
            + hashlib.sha256(str(item["source_identifier"]).encode()).hexdigest()[:16]
        )
        item["political_direction_mapping"] = None
        rows.append(item)
    return rows
