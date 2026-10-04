"""Independent schedule refresh, durable last-good cache and deterministic merge."""

from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import os
import re
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlparse
from services.runtime.store import RuntimeStateStore
from services.calendar.taxonomy import TAXONOMY
from services.calendar.sources import (
    SOURCES,
    ALL_ASSETS,
    event,
    RELEASES,
    fetch,
    parse_cftc,
    parse_eia_oil,
    parse_eia_storage,
    parse_fred,
    parse_ics,
    parse_bls_schedule,
    BLS_YEARLY_SCHEDULE_URL,
    parse_html_schedule,
    parse_fomc,
    parse_bea,
    FED_G17_FEED_URL,
    ISM_RELEASE_CALENDAR_URL,
    official_ism_schedule_urls,
    parse_g17,
    parse_ism,
    parse_earnings,
    parse_alpha_vantage_earnings_csv,
    ALPHA_VANTAGE_EARNINGS_URL,
    parse_issuer_earnings_ir,
    official_ir_detail_urls,
    merge_earnings_sources,
    MAJOR_ISSUER_IR,
    load_current_earnings_universe,
    parse_cme,
    parse_fec_elections,
    parse_treasury_auctions,
    parse_treasury_refunding,
    parse_treasury_debt_limit,
    parse_congress_floor,
    official_policy_detail_urls,
    parse_explicit_policy_dates,
    parse_official_policy_announcement,
    parse_budget_deadlines,
    parse_opec_future_dates,
    TREASURY_UPCOMING_AUCTIONS_URL,
    TREASURY_MARKETABLE_URL,
    TREASURY_DEBT_LIMIT_URL,
    WHITE_HOUSE_ACTIONS_URL,
    WHITE_HOUSE_BRIEFINGS_URL,
    SENATE_FLOOR_URL,
    HOUSE_LEGISLATIVE_URL,
    FEDERAL_REGISTER_URL,
    parse_official_structured,
    OFFICIAL_SOURCES,
)

ROOT = Path(__file__).resolve().parents[2]
SNAPSHOT = ROOT / "analysis/integration/part8_1/verified_schedule_snapshot.json"
ISM_VERIFIED_SNAPSHOT = (
    ROOT / "services/calendar/snapshots/ism_2026_verified_schedule.json"
)
US_ELECTION_VERIFIED_SNAPSHOT = ROOT / "services/calendar/snapshots/us_federal_election_2026.json"
US_BUDGET_VERIFIED_SNAPSHOT = ROOT / "services/calendar/snapshots/us_budget_deadline_2026.json"
OPEC_VERIFIED_SNAPSHOT = ROOT / "services/calendar/snapshots/opec_2026_verified_schedule.json"
TREASURY_VERIFIED_SNAPSHOT = ROOT / "services/calendar/snapshots/treasury_auction_2026q4.json"
CADENCE = 3600
ISM_SNAPSHOT_FALLBACK_HTTP_CODES = {403, 404, 429}


def _is_ism_captcha_challenge(text):
    value = (text or "").lower()
    return (
        "captcha_form" in value
        and ("grecaptcha" in value or "recaptcha" in value)
        and "/captcha_resp" in value
    )


def _load_ism_verified_snapshot(today, live_access_status="CAPTCHA_CHALLENGE"):
    if not ISM_VERIFIED_SNAPSHOT.is_file():
        raise ValueError("ISM_VERIFIED_SNAPSHOT_MISSING")
    raw = ISM_VERIFIED_SNAPSHOT.read_text(encoding="utf-8")
    try:
        data = json.loads(raw)
        verified_at = date.fromisoformat(data["verified_at"])
        valid_through = date.fromisoformat(data["valid_through"])
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        raise ValueError("ISM_VERIFIED_SNAPSHOT_SCHEMA_INVALID")

    if data.get("source_id") != "ism" or data.get("source_url") != ISM_RELEASE_CALENDAR_URL:
        raise ValueError("ISM_VERIFIED_SNAPSHOT_SOURCE_INVALID")
    if today < verified_at:
        raise ValueError("ISM_VERIFIED_SNAPSHOT_NOT_YET_VALID")
    if today > valid_through:
        raise ValueError("ISM_VERIFIED_SNAPSHOT_EXPIRED")
    if data.get("publisher_time_text") != "10:00 a.m. (EST)":
        raise ValueError("ISM_VERIFIED_SNAPSHOT_TIME_INVALID")

    rows = data.get("rows")
    if not isinstance(rows, list) or len(rows) != 12:
        raise ValueError("ISM_VERIFIED_SNAPSHOT_ROWS_INVALID")
    semantic_rows = []
    for row in rows:
        try:
            month = str(row["month"])
            year = int(row["year"])
            manufacturing_day = int(row["manufacturing_day"])
            services_day = int(row["services_day"])
        except (KeyError, TypeError, ValueError):
            raise ValueError("ISM_VERIFIED_SNAPSHOT_ROWS_INVALID")
        if year != 2026 or not re.fullmatch(r"[A-Z][a-z]+", month):
            raise ValueError("ISM_VERIFIED_SNAPSHOT_ROWS_INVALID")
        semantic_rows.append(
            f"{month} {year} {manufacturing_day} {services_day}"
        )

    semantic_text = " ".join(
        [
            "Release Dates for the ISM Manufacturing and Services PMI Reports",
            "The ISM Manufacturing PMI Report and ISM Services PMI Report are released at",
            data["publisher_time_text"],
            "2026 ISM PMI Reports Release Dates",
            "Month Manufacturing PMI Services PMI",
            *semantic_rows,
        ]
    )
    events = parse_ism(semantic_text)
    if len(events) != 24:
        raise ValueError("ISM_VERIFIED_SNAPSHOT_PARSE_INVALID")

    for item in events:
        item.update(
            source_url=ISM_RELEASE_CALENDAR_URL,
            source_role="OFFICIAL_PUBLISHED_SCHEDULE_VERIFIED_SNAPSHOT",
            schedule_basis=data["schedule_basis"],
            snapshot_verified_at=data["verified_at"],
            snapshot_valid_through=data["valid_through"],
            snapshot_verification_method=data["verification_method"],
        )
    metadata = {
        "schedule_delivery_mode": "VERIFIED_OFFICIAL_SNAPSHOT_FALLBACK",
        "live_access_status": live_access_status,
        "access_status": (
            "ACCESS_BLOCKED_CAPTCHA_SNAPSHOT_FALLBACK"
            if live_access_status == "CAPTCHA_CHALLENGE"
            else "ACCESS_FAILED_HTTP_SNAPSHOT_FALLBACK"
        ),
        "parser_status": "VERIFIED_SNAPSHOT_PARSED",
        "snapshot_verified_at": data["verified_at"],
        "snapshot_valid_through": data["valid_through"],
        "snapshot_source_url": data["source_url"],
    }
    return events, raw, metadata


def _load_us_election_verified_snapshot(today):
    if not US_ELECTION_VERIFIED_SNAPSHOT.is_file():
        raise ValueError("US_ELECTION_VERIFIED_SNAPSHOT_MISSING")
    raw = US_ELECTION_VERIFIED_SNAPSHOT.read_text(encoding="utf-8")
    data = json.loads(raw)
    election_day = date.fromisoformat(data["scheduled_date"])
    if today > election_day:
        raise ValueError("US_ELECTION_VERIFIED_SNAPSHOT_EXPIRED")
    row = {
        "event_id": f"us_elections:US_ELECTION:{election_day.isoformat()}:RELEASE",
        "event_type": "POLITICAL_FISCAL_POLICY",
        "event_subtype": "US_ELECTION",
        "title_ko": "미국 연방 총선·중간선거",
        "scheduled_date": election_day.isoformat(),
        "scheduled_at": None,
        "scheduled_time": None,
        "source_timezone": None,
        "timezone": None,
        "source": "FEC 미국 선거 일정",
        "source_id": "us_elections",
        "source_url": data["source_url"],
        "source_identifier": f"FEC:FEDERAL_GENERAL:{election_day.year}",
        "source_role": "OFFICIAL_PUBLISHED_SCHEDULE_VERIFIED_SNAPSHOT",
        "status": "SCHEDULED",
        "stage": "RELEASE",
        "verification_status": "DATE_ONLY_VERIFIED",
        "time_precision": "DATE_ONLY",
        "affected_assets": ["NQ", "GC", "SI", "CL", "NG"],
        "importance": "HIGH",
        "transmission": "공식 연방 총선 일정에 따른 관찰 맥락입니다. 방향을 확정하지 않습니다.",
        "chart_marker_status": "AVAILABLE_SCHEDULE_DATE",
        "scenario_link_status": "CONTEXT_ONLY",
        "part6_model_eligibility": "CONTEXT_ONLY",
        "snapshot_verified_at": data["verified_at"],
        "snapshot_verification_method": data["verification_method"],
        "schedule_basis": "FEC_VERIFIED_FEDERAL_GENERAL_ELECTION_DATE",
    }
    return [row], raw, {
        "schedule_delivery_mode": "VERIFIED_OFFICIAL_SNAPSHOT_FALLBACK",
        "snapshot_verified_at": data["verified_at"],
        "snapshot_source_url": data["source_url"],
    }



def _load_simple_verified_snapshot(path, source, today):
    if not path.is_file():
        raise ValueError(f"{source.upper()}_VERIFIED_SNAPSHOT_MISSING")
    raw = path.read_text(encoding="utf-8")
    data = json.loads(raw)
    rows = []
    for source_row in data.get("rows", []):
        day = date.fromisoformat(source_row["scheduled_date"])
        if day < today:
            continue
        subtype = source_row["event_subtype"]
        category, label, _ = TAXONOMY[subtype]
        item = event(
            source,
            subtype,
            source_row.get("title_ko") or label,
            day.isoformat(),
            category=category,
            precision=source_row.get("time_precision", "DATE_ONLY"),
            assets=source_row.get("affected_assets") or ALL_ASSETS,
            source_url=source_row.get("source_url") or data["source_url"],
            source_identifier=source_row.get("source_identifier") or f"{source}:{subtype}:{day.isoformat()}",
            source_role="OFFICIAL_PUBLISHED_SCHEDULE_VERIFIED_SNAPSHOT",
            schedule_basis=source_row.get("schedule_basis") or data.get("schedule_basis"),
            schedule_note=source_row.get("schedule_note"),
            security_type=source_row.get("security_type"),
            announcement_date=source_row.get("announcement_date"),
            settlement_date=source_row.get("settlement_date"),
        )
        rows.append(item)
    return rows, raw, {
        "schedule_delivery_mode": "VERIFIED_OFFICIAL_SNAPSHOT_FALLBACK",
        "snapshot_verified_at": data["verified_at"],
        "snapshot_source_url": data["source_url"],
    }


def _schedule_ticker(item):
    ticker = str(item.get("ticker") or "").upper()
    return "ALPHABET" if ticker in {"GOOG", "GOOGL"} else ticker


def _covered_earnings_symbols(item, universe):
    ticker = str(item.get("ticker") or "").upper()
    if ticker in {"GOOG", "GOOGL"}:
        return {symbol for symbol in {"GOOG", "GOOGL"} if symbol in universe}
    return {ticker} if ticker in universe else set()


def collect(source, today, fetcher=fetch):
    url = SOURCES[source][1]
    texts = []
    events = []
    coverage_metadata = {}
    if source == "fred_calendar":
        key = os.getenv("FRED_API_KEY")
        if not key:
            raise LookupError("FRED_KEY_REQUIRED")
        for rid in RELEASES:
            body = fetcher(
                url,
                {
                    "api_key": key,
                    "file_type": "json",
                    "release_id": rid,
                    "include_release_dates_with_no_data": "true",
                    "realtime_start": today.isoformat(),
                    "realtime_end": (today + timedelta(days=180)).isoformat(),
                    "sort_order": "asc",
                },
            )
            texts.append(body)
            events.extend(parse_fred(json.loads(body), rid))
        # FRED release 101 can enumerate daily dates; it is NOT a meeting calendar.
    elif source == "bls":
        body = fetcher(url)
        texts.append(body)
        events = parse_ics(body, source)
        yearly_url = BLS_YEARLY_SCHEDULE_URL.format(year=today.year)
        try:
            yearly_body = fetcher(yearly_url)
            texts.append(yearly_body)
            exact_rows = parse_bls_schedule(yearly_body)
        except Exception:
            exact_rows = []
        if exact_rows:
            merged = {}
            for item in events + exact_rows:
                key = (item.get("event_subtype"), item.get("scheduled_date"))
                prior = merged.get(key)
                if prior is None or (
                    item.get("scheduled_at") is not None
                    and prior.get("scheduled_at") is None
                ):
                    merged[key] = item
            events = list(merged.values())
            coverage_metadata["official_time_enrichment_status"] = (
                "BLS_EXPLICIT_YEARLY_SCHEDULE_APPLIED"
            )
    elif source == "us_elections":
        try:
            body = fetcher(url)
            texts.append(body)
            events = parse_fec_elections(body)
        except Exception:
            events = []
        if not any(event.get("scheduled_date", "") >= today.isoformat() for event in events):
            events, snapshot_raw, snapshot_metadata = _load_us_election_verified_snapshot(today)
            texts = [snapshot_raw]
            coverage_metadata.update(snapshot_metadata)
    elif source == "earnings":
        universe, universe_metadata = load_current_earnings_universe()
        provider_events = []
        provider_status = {}
        finnhub_key = os.getenv("FINNHUB_API_KEY")
        if finnhub_key:
            try:
                body = fetcher(
                    url,
                    {
                        "token": finnhub_key,
                        "from": today.isoformat(),
                        "to": (today + timedelta(days=90)).isoformat(),
                    },
                )
                texts.append(body)
                finnhub_events = parse_earnings(json.loads(body))
                provider_events.extend(finnhub_events)
                provider_status["finnhub_event_count"] = len(finnhub_events)
            except Exception as exc:
                provider_status["finnhub_error"] = type(exc).__name__
        else:
            provider_status["finnhub_error"] = "KEY_MISSING"

        alpha_key = os.getenv("ALPHAVANTAGE_API_KEY")
        if alpha_key:
            try:
                alpha_body = fetcher(
                    ALPHA_VANTAGE_EARNINGS_URL,
                    {
                        "function": "EARNINGS_CALENDAR",
                        "horizon": "3month",
                        "apikey": alpha_key,
                    },
                )
                texts.append(alpha_body)
                alpha_events = parse_alpha_vantage_earnings_csv(alpha_body)
                provider_events.extend(alpha_events)
                provider_status["alpha_vantage_event_count"] = len(alpha_events)
            except Exception as exc:
                provider_status["alpha_vantage_error"] = type(exc).__name__
        else:
            provider_status["alpha_vantage_error"] = "KEY_MISSING"

        official_events = []
        official_pages_checked = 0
        official_pages_failed = 0
        for ticker, (company_name, issuer_url) in MAJOR_ISSUER_IR.items():
            admitted = ticker in universe or (
                ticker == "GOOGL" and ("GOOG" in universe or "GOOGL" in universe)
            )
            if not admitted:
                continue
            try:
                issuer_body = fetcher(issuer_url)
            except Exception:
                official_pages_failed += 1
                continue
            official_pages_checked += 1
            texts.append(issuer_body)
            issuer_events = parse_issuer_earnings_ir(
                issuer_body, ticker, company_name, issuer_url
            )
            for detail_url in official_ir_detail_urls(issuer_body, issuer_url):
                try:
                    detail_body = fetcher(detail_url)
                except Exception:
                    official_pages_failed += 1
                    continue
                official_pages_checked += 1
                texts.append(detail_body)
                issuer_events.extend(
                    parse_issuer_earnings_ir(
                        detail_body, ticker, company_name, detail_url
                    )
                )
            official_events.extend(issuer_events)

        official_events = [
            item
            for item in official_events
            if item.get("scheduled_date", "") >= today.isoformat()
        ]
        events = merge_earnings_sources(provider_events, official_events)
        matched_symbols = set().union(
            *[
                _covered_earnings_symbols(event, universe)
                for event in events
                if event.get("ticker")
            ]
        ) if events else set()
        for event in events:
            covered = sorted(_covered_earnings_symbols(event, universe))
            if covered:
                event["covered_tickers"] = covered
        matched_companies = {
            _schedule_ticker(event) for event in events if _schedule_ticker(event)
        }
        estimated_count = sum(
            1
            for event in events
            if event.get("source_role") == "THIRD_PARTY_PROVIDER_ESTIMATED_SCHEDULE"
        )
        coverage_metadata = {
            **universe_metadata,
            **provider_status,
            "matched_earnings_security_count": len(matched_symbols),
            "matched_earnings_company_count": len(matched_companies),
            "earnings_universe_coverage_pct": round(
                100.0 * len(matched_symbols) / max(1, int(universe_metadata["universe_security_count"])),
                1,
            ),
            "missing_earnings_tickers": ",".join(
                sorted(set(universe) - matched_symbols)
            ),
            "missing_future_date_tickers": sorted(set(universe) - matched_symbols),
            "future_earnings_event_count": len(events),
            "estimated_earnings_event_count": estimated_count,
            "provider_estimated_coverage_pct": round(100.0*len(set().union(*[_covered_earnings_symbols(event,universe) for event in provider_events]) if provider_events else set())/max(1,len(universe)),1),
            "official_ir_pages_checked": official_pages_checked,
            "official_ir_pages_failed": official_pages_failed,
            "official_ir_future_event_count": len(official_events),
            "official_confirmed_coverage_pct": round(100.0*len(set().union(*[_covered_earnings_symbols(event,universe) for event in official_events]) if official_events else set())/max(1,len(universe)),1),
            "universe_coverage_status": "CURRENT_DASHBOARD_UNIVERSE_AVAILABLE",
        }
        if not events:
            raise ValueError("NO_EARNINGS_ROWS_FROM_ANY_PROVIDER")

    elif source == "treasury":
        treasury_texts = []
        events = []
        try:
            auction_body = fetcher(TREASURY_UPCOMING_AUCTIONS_URL)
            treasury_texts.append(auction_body)
            events.extend(parse_treasury_auctions(auction_body))
        except Exception:
            pass
        try:
            marketable_body = fetcher(TREASURY_MARKETABLE_URL)
            treasury_texts.append(marketable_body)
            refunding_links = official_policy_detail_urls(
                marketable_body,
                TREASURY_MARKETABLE_URL,
                keywords=("quarterly refunding", "refunding", "treasury"),
                limit=12,
            )
            for detail_url in refunding_links:
                try:
                    detail = fetcher(detail_url)
                except Exception:
                    continue
                treasury_texts.append(detail)
                events.extend(parse_treasury_refunding(detail))
        except Exception:
            pass
        try:
            debt_body = fetcher(TREASURY_DEBT_LIMIT_URL)
            treasury_texts.append(debt_body)
            events.extend(parse_treasury_debt_limit(debt_body))
        except Exception:
            pass
        snapshot_events, snapshot_raw, snapshot_metadata = _load_simple_verified_snapshot(
            TREASURY_VERIFIED_SNAPSHOT, "treasury", today
        )
        events.extend(snapshot_events)
        treasury_texts.append(snapshot_raw)
        if not treasury_texts[:-1]:
            coverage_metadata.update(snapshot_metadata)
        texts.extend(treasury_texts)
        url = TREASURY_UPCOMING_AUCTIONS_URL

    elif source == "legislation":
        legislation_texts = []
        events = []
        for chamber, chamber_url in (
            ("senate", SENATE_FLOOR_URL),
            ("house", HOUSE_LEGISLATIVE_URL),
        ):
            try:
                body = fetcher(chamber_url)
            except Exception:
                continue
            legislation_texts.append(body)
            events.extend(parse_congress_floor(body, chamber))
        texts.extend(legislation_texts)
        url = SENATE_FLOOR_URL

    elif source == "budget":
        budget_texts = []
        events = []
        try:
            listing = fetcher(WHITE_HOUSE_BRIEFINGS_URL)
            budget_texts.append(listing)
            events.extend(parse_budget_deadlines(listing, WHITE_HOUSE_BRIEFINGS_URL))
            for detail_url in official_policy_detail_urls(
                listing,
                WHITE_HOUSE_BRIEFINGS_URL,
                keywords=("appropriation", "budget", "funding", "continuing"),
                limit=18,
            ):
                try:
                    detail = fetcher(detail_url)
                except Exception:
                    continue
                budget_texts.append(detail)
                events.extend(parse_budget_deadlines(detail, detail_url))
        except Exception:
            pass
        snapshot_events, snapshot_raw, snapshot_metadata = _load_simple_verified_snapshot(
            US_BUDGET_VERIFIED_SNAPSHOT, "budget", today
        )
        events.extend(snapshot_events)
        budget_texts.append(snapshot_raw)
        if not budget_texts[:-1]:
            coverage_metadata.update(snapshot_metadata)
        texts.extend(budget_texts)
        url = WHITE_HOUSE_BRIEFINGS_URL

    elif source in {"executive", "tariffs", "sanctions", "geopolitical"}:
        body = fetcher(url)
        texts.append(body)
        events = parse_explicit_policy_dates(body, source, url)
        events.extend(parse_official_policy_announcement(body, source, url))
        keywords = {
            "executive": ("executive order", "memorandum", "proclamation", "presidential"),
            "tariffs": ("tariff", "section 301", "section 232", "trade"),
            "sanctions": ("sanction", "general license", "ofac"),
            "geopolitical": ("ceasefire", "peace", "summit", "agreement"),
        }[source]
        for detail_url in official_policy_detail_urls(body, url, keywords=keywords, limit=16):
            try:
                detail = fetcher(detail_url)
            except Exception:
                continue
            texts.append(detail)
            events.extend(parse_explicit_policy_dates(detail, source, detail_url))
            events.extend(parse_official_policy_announcement(detail, source, detail_url))

    elif source == "opec":
        opec_texts = []
        events = []
        try:
            listing = fetcher(url)
            opec_texts.append(listing)
            events.extend(parse_opec_future_dates(listing, url))
            for detail_url in official_policy_detail_urls(
                listing, url, keywords=("meeting", "opec", "jmmc"), limit=20
            ):
                try:
                    detail = fetcher(detail_url)
                except Exception:
                    continue
                opec_texts.append(detail)
                events.extend(parse_opec_future_dates(detail, detail_url))
        except Exception:
            pass
        snapshot_events, snapshot_raw, snapshot_metadata = _load_simple_verified_snapshot(
            OPEC_VERIFIED_SNAPSHOT, "opec", today
        )
        events.extend(snapshot_events)
        opec_texts.append(snapshot_raw)
        if not opec_texts[:-1]:
            coverage_metadata.update(snapshot_metadata)
        texts.extend(opec_texts)

    elif source == "regulatory":
        body = fetcher(
            FEDERAL_REGISTER_URL,
            {
                "per_page": 1000,
                "order": "oldest",
                "conditions[effective_date][gte]": today.isoformat(),
                "conditions[effective_date][lte]": (today + timedelta(days=180)).isoformat(),
            },
        )
        texts.append(body)
        events = parse_official_structured(body, source)
        url = FEDERAL_REGISTER_URL

    elif source == "fed_g17":
        try:
            body = fetcher(url)
            texts.append(body)
            events = parse_g17(body)
        except Exception:
            events = []
        if not any(event["scheduled_date"] >= today.isoformat() for event in events):
            url = FED_G17_FEED_URL
            body = fetcher(url)
            texts.append(body)
            events = parse_g17(body)
        for item in events:
            item["source_url"] = url
    elif source == "ism":
        attempted_urls = set()
        live_access_status = None
        body = ""
        try:
            attempted_urls.add(url)
            body = fetcher(url)
            texts.append(body)
        except HTTPError as exc:
            if exc.code not in ISM_SNAPSHOT_FALLBACK_HTTP_CODES:
                raise
            live_access_status = f"HTTP_{exc.code}"

        captcha_seen = _is_ism_captcha_challenge(body)
        if captcha_seen:
            live_access_status = "CAPTCHA_CHALLENGE"
        events = parse_ism(body) if body else []

        if (
            body
            and not any(event["scheduled_date"] >= today.isoformat() for event in events)
        ):
            for linked_url in official_ism_schedule_urls(body, url):
                attempted_urls.add(linked_url)
                try:
                    linked_body = fetcher(linked_url)
                    texts.append(linked_body)
                except HTTPError as exc:
                    if exc.code not in ISM_SNAPSHOT_FALLBACK_HTTP_CODES:
                        raise
                    live_access_status = f"HTTP_{exc.code}"
                    continue
                if _is_ism_captcha_challenge(linked_body):
                    live_access_status = "CAPTCHA_CHALLENGE"
                linked_events = parse_ism(linked_body)
                if any(
                    event["scheduled_date"] >= today.isoformat()
                    for event in linked_events
                ):
                    url = linked_url
                    events = linked_events
                    live_access_status = None
                    break

        if (
            not any(event["scheduled_date"] >= today.isoformat() for event in events)
            and ISM_RELEASE_CALENDAR_URL not in attempted_urls
        ):
            attempted_urls.add(ISM_RELEASE_CALENDAR_URL)
            try:
                direct_body = fetcher(ISM_RELEASE_CALENDAR_URL)
                texts.append(direct_body)
            except HTTPError as exc:
                if exc.code not in ISM_SNAPSHOT_FALLBACK_HTTP_CODES:
                    raise
                live_access_status = f"HTTP_{exc.code}"
            else:
                if _is_ism_captcha_challenge(direct_body):
                    live_access_status = "CAPTCHA_CHALLENGE"
                direct_events = parse_ism(direct_body)
                if any(
                    event["scheduled_date"] >= today.isoformat()
                    for event in direct_events
                ):
                    url = ISM_RELEASE_CALENDAR_URL
                    events = direct_events
                    live_access_status = None

        if (
            not any(event["scheduled_date"] >= today.isoformat() for event in events)
            and live_access_status is not None
        ):
            events, snapshot_raw, snapshot_metadata = _load_ism_verified_snapshot(
                today, live_access_status
            )
            texts = [snapshot_raw]
            url = ISM_RELEASE_CALENDAR_URL
            coverage_metadata.update(snapshot_metadata)

        for item in events:
            item["source_url"] = url
    else:
        if source == "policy_calendar":
            url = os.getenv("OFFICIAL_POLICY_CALENDAR_URL")
            if not url:
                raise LookupError("OFFICIAL_SOURCE_NOT_CONFIGURED")
            host = urlparse(url).hostname or ""
            if urlparse(url).scheme != "https" or not (
                host.endswith(".gov") or host.endswith(".europa.eu")
            ):
                raise ValueError("OFFICIAL_HTTPS_SOURCE_REQUIRED")
        body = fetcher(url)
        texts.append(body)
        if source == "policy_calendar":
            events = parse_ics(body, source)
        elif source == "fed":
            events = parse_fomc(body)
        elif source == "bea":
            events = parse_bea(body)
        elif source == "cftc_schedule":
            events = parse_cftc(body)
        elif source == "eia_petroleum":
            events = parse_eia_oil(body, today)
        elif source == "eia_storage":
            events = parse_eia_storage(body, today)
        elif source == "cme_calendar":
            events = parse_cme(body)
        elif source in OFFICIAL_SOURCES:
            events = parse_official_structured(body, source)
        else:
            events = parse_html_schedule(body, source)
    events = [e for e in events if e["scheduled_date"] >= today.isoformat()]
    deduped = {}
    for item in events:
        semantic_sources = {"budget", "opec", "treasury"}
        if item.get("source_id") in semantic_sources:
            discriminator = (
                item.get("security_type")
                if item.get("source_id") == "treasury"
                and item.get("event_subtype") == "TREASURY_AUCTION"
                else None
            )
            key = (
                item.get("source_id"),
                item.get("event_subtype"),
                item.get("scheduled_date"),
                item.get("stage"),
                discriminator,
            )
        else:
            key = (
                item.get("source_id"),
                item.get("event_subtype"),
                item.get("scheduled_date"),
                item.get("stage"),
                item.get("source_identifier"),
            )
        prior = deduped.get(key)
        if prior is None or (
            item.get("source_role") != "OFFICIAL_PUBLISHED_SCHEDULE_VERIFIED_SNAPSHOT"
            and prior.get("source_role") == "OFFICIAL_PUBLISHED_SCHEDULE_VERIFIED_SNAPSHOT"
        ):
            deduped[key] = item
    events = list(deduped.values())
    if source == "treasury":
        coverage_metadata["treasury_coverage"]={
            "auction":sum(item.get("event_subtype")=="TREASURY_AUCTION" for item in events),
            "quarterly_refunding":sum(item.get("event_subtype")=="TREASURY_REFUNDING" for item in events),
            "debt_limit":sum(item.get("event_subtype")=="DEBT_CEILING_DEADLINE" for item in events),
        }
    elif source == "legislation":
        coverage_metadata["congress_chamber_status"]={
            "senate_event_count":sum(str(item.get("source_identifier","")).startswith("SENATE:") for item in events),
            "house_event_count":sum(str(item.get("source_identifier","")).startswith("HOUSE:") for item in events),
        }
    elif source == "regulatory":
        coverage_metadata["federal_register_query_window"]={"start":today.isoformat(),"end":(today+timedelta(days=180)).isoformat()}
        coverage_metadata["relevant_document_count"]=len(events)
    if source == "earnings" and coverage_metadata:
        coverage_metadata.update(
            matched_earnings_company_count=len(
                {_schedule_ticker(event) for event in events if _schedule_ticker(event)}
            ),
            future_earnings_event_count=len(events),
        )
        for item in events:
            item.update(
                matched_earnings_security_count=coverage_metadata[
                    "matched_earnings_security_count"
                ],
                future_earnings_event_count=coverage_metadata[
                    "future_earnings_event_count"
                ],
            )
    if not events:
        verified_empty_sources = {
            "executive",
            "tariffs",
            "sanctions",
            "geopolitical",
            "legislation",
            "regulatory",
        }
        if source in verified_empty_sources and texts:
            coverage_metadata["verified_empty_schedule"] = True
            coverage_metadata["verified_empty_reason"] = (
                "OFFICIAL_SOURCE_REACHED_NO_EXPLICIT_FUTURE_DATE"
            )
        else:
            reason = {
                "cme_calendar": "NO_VERIFIED_PUBLIC_CME_STRUCTURED_ROWS",
                "dol": "NO_EXPLICIT_DOL_FUTURE_SCHEDULE",
            }.get(source, "NO_VERIFIABLE_FUTURE_SCHEDULE_ROWS")
            raise ValueError(reason)
    for e in events:
        if source == "policy_calendar":
            e["source_url"] = url
    return (
        events,
        hashlib.sha256("\n".join(texts).encode()).hexdigest(),
        url,
        coverage_metadata,
    )


def _active_schedule_event(item):
    return str(item.get("status") or "SCHEDULED").upper() not in {
        "CANCELLED",
        "POSTPONED",
    }


def _schedule_identity(item):
    source = item.get("source_id") or ""
    subtype = item.get("event_subtype") or item.get("event_type") or ""
    if item.get("event_type") == "EARNINGS" and item.get("ticker"):
        fiscal = (
            f"{item.get('fiscal_year')}:Q{item.get('fiscal_quarter')}"
            if item.get("fiscal_year") and item.get("fiscal_quarter")
            else "NEXT"
        )
        return (source, subtype, item.get("ticker"), fiscal)
    identifier = item.get("source_identifier")
    if identifier and not re.search(r":20\d{2}-\d{2}-\d{2}$", str(identifier)):
        return (source, subtype, str(identifier))
    monthly = {
        "CPIAUCSL",
        "CPILFESL",
        "PPIFIS",
        "PCEPI",
        "PCEPILFE",
        "PAYEMS",
        "UNRATE",
        "AVERAGE_HOURLY_EARNINGS",
        "GDPC1",
        "RETAIL_SALES",
        "INDPRO",
    }
    day = item.get("scheduled_date") or item.get("display_date") or ""
    if subtype in monthly and len(day) >= 7:
        return (source, subtype, day[:7])
    return (source, subtype, identifier or item.get("event_id") or day)


def _annotate_schedule_changes(prior_events, events, stamp):
    prior = {}
    for item in prior_events or []:
        prior[_schedule_identity(item)] = item
    current_keys = set()
    counts = {
        "new_schedule_event_count": 0,
        "rescheduled_event_count": 0,
        "time_confirmed_event_count": 0,
        "time_changed_event_count": 0,
        "status_changed_event_count": 0,
        "cancelled_event_count": 0,
    }
    for item in events:
        key = _schedule_identity(item)
        current_keys.add(key)
        previous = prior.get(key)
        if previous is None and item.get("event_type") == "EARNINGS" and item.get("ticker"):
            ticker = _schedule_ticker(item)
            candidates = [
                prior_item
                for prior_item in (prior_events or [])
                if prior_item.get("event_type") == "EARNINGS"
                and _schedule_ticker(prior_item) == ticker
            ]
            if len(candidates) == 1:
                previous = candidates[0]
        change = "UNCHANGED"
        if previous is None:
            change = "NEW"
            counts["new_schedule_event_count"] += 1
        elif previous.get("scheduled_date") != item.get("scheduled_date"):
            change = "RESCHEDULED"
            counts["rescheduled_event_count"] += 1
        elif previous.get("scheduled_at") is None and item.get("scheduled_at") is not None:
            change = "TIME_CONFIRMED"
            counts["time_confirmed_event_count"] += 1
        elif (
            previous.get("time_precision") in {None, "DATE_ONLY", "TIME_UNKNOWN"}
            and item.get("time_precision") in {"BMO", "AMC", "DURING_SESSION"}
        ):
            change = "TIME_CONFIRMED"
            counts["time_confirmed_event_count"] += 1
        elif (
            previous.get("scheduled_at") is not None
            and item.get("scheduled_at") is not None
            and previous.get("scheduled_at") != item.get("scheduled_at")
        ):
            change = "TIME_CHANGED"
            counts["time_changed_event_count"] += 1
        elif str(previous.get("status") or "SCHEDULED").upper() != str(
            item.get("status") or "SCHEDULED"
        ).upper():
            change = "STATUS_CHANGED"
            counts["status_changed_event_count"] += 1
        if str(item.get("status") or "").upper() == "CANCELLED":
            counts["cancelled_event_count"] += 1
        item["schedule_change"] = change
        if change != "UNCHANGED":
            item["schedule_change_detected_at"] = stamp
            if previous:
                item["previous_scheduled_date"] = previous.get("scheduled_date")
                item["previous_scheduled_at"] = previous.get("scheduled_at")
                item["previous_status"] = previous.get("status")
    refresh_day = stamp[:10]
    relevant_prior_keys = {
        _schedule_identity(item)
        for item in (prior_events or [])
        if item.get("scheduled_date", "") >= refresh_day
    }
    counts["removed_from_latest_source_count"] = len(
        relevant_prior_keys - current_keys
    )
    counts["schedule_revision_count"] = sum(
        counts[key]
        for key in (
            "rescheduled_event_count",
            "time_confirmed_event_count",
            "time_changed_event_count",
            "status_changed_event_count",
            "cancelled_event_count",
        )
    )
    return counts


def _source_configured(source):
    if source == "earnings":
        return True
    if source == "policy_calendar":
        return bool(os.getenv("OFFICIAL_POLICY_CALENDAR_URL"))
    if source == "fred_calendar":
        return bool(os.getenv("FRED_API_KEY"))
    return True


def refresh_source(source, store=None, now=None, fetcher=fetch):
    store = store or RuntimeStateStore()
    now = now or datetime.now(timezone.utc)
    stamp = now.isoformat()
    baseline = (
        json.loads(SNAPSHOT.read_text()) if SNAPSHOT.exists() else {"sources": []}
    )
    prior = store.read("calendar", source) or next(
        (r for r in baseline["sources"] if r["source_id"] == source), {}
    )
    status = {
        "source_id": source,
        "provider": SOURCES[source][0],
        "source_url": SOURCES[source][1],
        "configured": _source_configured(source),
        "last_attempt": stamp,
        "next_retry_at": (now + timedelta(seconds=CADENCE)).isoformat(),
        "update_cadence_seconds": CADENCE,
        "affected_components": ["이벤트 캘린더", "다음 주요 이벤트"],
        "last_successful_update": prior.get("last_successful_update"),
        "fetched_at": prior.get("fetched_at"),
        "events": prior.get("events", []),
        "source_document_sha256": prior.get("source_document_sha256"),
        "classification": "SOURCE_GAP" if source in {"dol","cme_calendar","policy_calendar","supply_disruptions"} else "AUTO",
        "coverage_completeness": "EXPLICIT_PUBLISHER_DATES_ONLY_NOT_COMPREHENSIVE",
    }
    if source == "earnings":
        status.update(
            official_ir_collection_enabled=True,
            finnhub_configured=bool(os.getenv("FINNHUB_API_KEY")),
            alpha_vantage_configured=bool(os.getenv("ALPHAVANTAGE_API_KEY")),
            universe_security_count=prior.get("universe_security_count"),
            universe_source_role=prior.get("universe_source_role"),
            matched_earnings_security_count=prior.get(
                "matched_earnings_security_count", 0
            ),
            future_earnings_event_count=prior.get("future_earnings_event_count", 0),
            universe_coverage_status=prior.get(
                "universe_coverage_status", "CURRENT_DASHBOARD_UNIVERSE_UNAVAILABLE"
            ),
        )
        try:
            _, universe_metadata = load_current_earnings_universe()
            status.update(
                **universe_metadata,
                universe_coverage_status="CURRENT_DASHBOARD_UNIVERSE_AVAILABLE",
            )
        except ValueError:
            status.update(
                universe_security_count=None,
                universe_source_role=None,
                matched_earnings_security_count=0,
                future_earnings_event_count=0,
                universe_coverage_status="CURRENT_DASHBOARD_UNIVERSE_UNAVAILABLE",
            )
    try:
        events, digest, url, coverage_metadata = collect(source, now.date(), fetcher)
        if coverage_metadata.get("verified_empty_schedule"):
            retained = [
                dict(item)
                for item in prior.get("events", [])
                if item.get("scheduled_date", "") >= now.date().isoformat()
                and _active_schedule_event(item)
            ]
            for item in retained:
                item["schedule_retention_status"] = (
                    "RETAINED_LAST_VERIFIED_NOT_IN_LATEST_SOURCE"
                )
            if retained:
                events = retained
                coverage_metadata["retained_prior_future_event_count"] = len(retained)
        change_metadata = _annotate_schedule_changes(
            prior.get("events", []), events, stamp
        )
        coverage_metadata.update(change_metadata)
        for e in events:
            e.update(
                fetched_at=stamp, available_at=stamp, source_document_sha256=digest
            )
        success_payload = {
            "status": (
                "VERIFIED_NO_FUTURE_SCHEDULE"
                if coverage_metadata.get("verified_empty_schedule") and not events
                else "VERIFIED_FUTURE_SCHEDULE"
            ),
            "access_status": "ACCESS_OK",
            "parser_status": "PARSED",
            "events": events,
            "fetched_at": stamp,
            "last_successful_update": stamp,
            "source_document_sha256": digest,
            "source_url": url,
            "error_state": None,
            "error_message_safe": None,
            "safe_error_reason": None,
        }
        # Source-specific metadata may intentionally refine generic transport/parser
        # status (for example, a verified snapshot used after CAPTCHA/HTTP blocking).
        # Merge dictionaries instead of passing duplicate keyword arguments.
        success_payload.update(coverage_metadata)
        success_payload["fallback_mode"] = "VERIFIED_SNAPSHOT" if str(success_payload.get("schedule_delivery_mode","")).startswith("VERIFIED_OFFICIAL_SNAPSHOT") else "LIVE_OFFICIAL_SOURCE"
        verified=success_payload.get("snapshot_verified_at")
        if verified:
            try:
                verified_day=date.fromisoformat(str(verified)[:10])
                success_payload["snapshot_age_days"]=(now.date()-verified_day).days
            except ValueError:
                success_payload["snapshot_age_days"]=None
        status.update(success_payload)
        if status["events"] and source=="supply_disruptions": status["classification"]="AUTO"
    except Exception as exc:
        access_ok = isinstance(exc, ValueError)
        safe_reason = (
            f"HTTP_{exc.code}"
            if isinstance(exc, HTTPError)
            else str(exc)
            if re.fullmatch(r"[A-Z0-9_]+", str(exc))
            else type(exc).__name__
        )
        status.update(
            status=(
                "PROVIDER_UNAVAILABLE"
                if isinstance(exc, LookupError)
                else "SOURCE_ERROR"
            ),
            error_state=type(exc).__name__,
            access_status=(
                "ACCESS_OK"
                if access_ok
                else "NOT_CONFIGURED"
                if isinstance(exc, LookupError)
                else "ACCESS_FAILED"
            ),
            parser_status="PARSER_FAILED" if access_ok else "NOT_RUN",
            safe_error_reason=safe_reason,
            error_message_safe=(
                "필수 공급자 설정 없음"
                if isinstance(exc, LookupError)
                else "공식 일정 접근 또는 형식 확인 실패 · 마지막 검증 자료 보존"
            ),
            coverage_unavailable=True,
        )
    status["event_count"] = len(status["events"])
    future = [
        e
        for e in status["events"]
        if e.get("scheduled_date", "") >= now.date().isoformat()
        and _active_schedule_event(e)
    ]
    status["future_event_count"] = len(future)
    status["nearest_verified_future_event"] = min(
        (e.get("scheduled_at") or e.get("scheduled_date") for e in future),
        default=None,
    )
    status["affected_event_subtypes"] = sorted(
        {e.get("event_subtype") for e in status["events"] if e.get("event_subtype")}
    )
    store.write("calendar", source, status)
    return status


def refresh_all(store=None, now=None):
    store = store or RuntimeStateStore()
    with ThreadPoolExecutor(max_workers=6) as pool:
        return list(
            pool.map(lambda source: refresh_source(source, store, now), SOURCES)
        )


def schedule_state(store=None, now=None):
    store = store or RuntimeStateStore()
    now = now or datetime.now(timezone.utc)
    baseline = (
        json.loads(SNAPSHOT.read_text()) if SNAPSHOT.exists() else {"sources": []}
    )
    cached = {s["source_id"]: s for s in baseline["sources"]}
    events = []
    statuses = []
    for source in SOURCES:
        runtime = store.read("calendar", source)
        record = (
            runtime
            or cached.get(source)
            or {
                "source_id": source,
                "provider": SOURCES[source][0],
                "source_url": SOURCES[source][1],
                "status": "PROVIDER_UNAVAILABLE",
                "events": [],
                "last_successful_update": None,
                "configured": False,
            }
        )
        record.setdefault("access_status", "NOT_ATTEMPTED")
        record.setdefault("classification", "SOURCE_GAP" if source in {"dol","cme_calendar","policy_calendar","supply_disruptions"} else "AUTO")
        record.setdefault("coverage_completeness", "EXPLICIT_PUBLISHER_DATES_ONLY_NOT_COMPREHENSIVE")
        record.setdefault("parser_status", "NOT_RUN")
        record.setdefault("event_count", len(record.get("events", [])))
        retained_future = [
            event
            for event in record.get("events", [])
            if event.get("scheduled_date", "") >= now.date().isoformat()
            and _active_schedule_event(event)
        ]
        record.setdefault("future_event_count", len(retained_future))
        record.setdefault(
            "nearest_verified_future_event",
            min(
                (
                    event.get("scheduled_at") or event.get("scheduled_date")
                    for event in retained_future
                ),
                default=None,
            ),
        )
        record.setdefault("last_attempt", None)
        record.setdefault("next_retry_at", None)
        record.setdefault("affected_event_subtypes", sorted({
            e.get("event_subtype") for e in record.get("events", []) if e.get("event_subtype")
        }))
        record.setdefault("safe_error_reason", record.get("error_message_safe"))
        stamp = record.get("last_successful_update")
        age = (now - datetime.fromisoformat(stamp)).total_seconds() if stamp else None
        freshness = (
            "STALE"
            if age is not None and age > 2 * 86400
            else "CURRENT_SCHEDULED" if age is not None else "UNAVAILABLE"
        )
        statuses.append(
            {k: v for k, v in record.items() if k != "events"}
            | {
                "freshness_status": freshness,
                "age_seconds": age,
                "realtime_claim": False,
                "record_origin": "RUNTIME" if runtime else "TRACKED_VERIFIED_SNAPSHOT",
                "connection_status": (
                    record["status"]
                    if runtime
                    else "CACHED_SNAPSHOT_NOT_LOCAL_CONNECTION"
                ),
                "configured": _source_configured(source),
            }
        )
        for event in record.get("events", []):
            events.append(
                {
                    **event,
                    "freshness_status": freshness,
                    "source_connection_status": record["status"],
                }
            )
    return events, statuses


def merge_events(history, scheduled):
    aliases = {"RSAFS": "RETAIL_SALES"}
    merged = {}
    # History takes precedence for actual/revised; schedules can supply verified time.
    for item in sorted(
        scheduled + history,
        key=lambda e: (
            e.get("source_role") == "OFFICIAL_RELEASE_HISTORY",
            e.get("scheduled_at") is not None,
            e.get("source_role") == "OFFICIAL_ISSUER_PUBLISHED_SCHEDULE",
            e.get("source_id", ""),
        ),
    ):
        key = (
            item["event_type"],
            aliases.get(item.get("event_subtype"), item.get("event_subtype")),
            (item.get("scheduled_date") or item.get("display_date", ""))[:10],
            item.get("stage", "RELEASE"),
        )
        if item.get("event_type") == "EARNINGS":
            key += (_schedule_ticker(item) or item.get("company_name") or item.get("title_ko"),)
        elif item["event_type"] in {
            "POLITICAL_FISCAL_POLICY",
            "GEOPOLITICAL",
        } or item.get("event_subtype") in {
            "OPEC_MEETING",
            "OPEC_PLUS_MEETING",
            "FED_SPEECH",
        }:
            key += (item.get("source_identifier") or item.get("title_ko"),)
        prior = merged.get(key)
        if prior:
            retained = {k: v for k, v in item.items() if v is not None}
            merged[key] = {
                **prior,
                **retained,
                "source_references": sorted(
                    set(
                        prior.get(
                            "source_references",
                            [prior.get("source_url") or prior.get("source", "")],
                        )
                        + [item.get("source_url") or item.get("source", "")]
                    )
                ),
            }
        else:
            merged[key] = dict(item)
    from .service import normalize_event

    return sorted(
        (normalize_event(e) for e in merged.values()),
        key=lambda e: (
            e.get("display_date", ""),
            e.get("scheduled_at") or "",
            e["event_id"],
        ),
    )


def upcoming(events, days=30, now=None):
    from zoneinfo import ZoneInfo

    now = now or datetime.now(timezone.utc)
    today = now.astimezone(ZoneInfo("Asia/Seoul")).date()
    end = today + timedelta(days=days)
    rows = []
    for e in events:
        d = e.get("display_date", "")
        if not (today.isoformat() <= d <= end.isoformat()):
            continue
        if str(e.get("status") or "").upper() in {"RELEASED", "CANCELLED", "POSTPONED"}:
            continue
        if e.get("scheduled_at") and datetime.fromisoformat(e["scheduled_at"]) <= now:
            continue
        rows.append(e)
    return sorted(
        rows,
        key=lambda e: (
            e.get("importance") != "HIGH",
            e["display_date"],
            e.get("scheduled_at") or "",
            e["event_id"],
        ),
    )


def nearest_high(events, now=None):
    from zoneinfo import ZoneInfo

    now = now or datetime.now(timezone.utc)
    today = now.astimezone(ZoneInfo("Asia/Seoul")).date().isoformat()
    rows = [
        e
        for e in upcoming(events, 365, now)
        if e.get("importance") == "HIGH"
        and e.get("freshness_status") != "STALE"
        and e.get("verification_status")
        in {"VERIFIED_FUTURE_SCHEDULE", "DATE_ONLY_VERIFIED"}
        and (e.get("scheduled_at") or e["display_date"] > today)
    ]
    return (
        min(
            rows,
            key=lambda e: (
                e["display_date"],
                e.get("scheduled_at") or "",
                e["event_id"],
            ),
        )
        if rows
        else None
    )


def taxonomy_coverage(statuses, events):
    from .taxonomy import TAXONOMY, COVERAGE_ALIASES

    available = {s["source_id"]: s for s in statuses}
    rows = []
    future_events = upcoming(events, 365)
    for subtype, (category, label, sources) in TAXONOMY.items():
        live = [
            s
            for s in sources
            if available.get(s, {}).get("status")
            in {"VERIFIED_FUTURE_SCHEDULE", "VERIFIED_NO_FUTURE_SCHEDULE"}
            and available[s].get("freshness_status") != "STALE"
        ]
        # A working source does not prove that a specific subtype is covered.
        aliases = COVERAGE_ALIASES
        present = any(
            e.get("source_id") in live
            and e.get("status") == "SCHEDULED"
            and (
                e.get("event_subtype") in aliases.get(subtype, {subtype})
                or subtype in {"NDX_EARNINGS", "NDX_MAJOR_EARNINGS"}
                and e.get("event_type") == "EARNINGS"
                or subtype == "FUTURES_LIFECYCLE"
                and e.get("event_type") == "FUTURES_OPTIONS"
                or e.get("event_type") == "FUTURES_OPTIONS"
                and e.get("stage")
                == {
                    "FUTURES_EXPIRY": "EXPIRATION",
                    "OPTIONS_EXPIRY": "OPTIONS_EXPIRATION",
                }.get(subtype, subtype)
            )
            for e in future_events
        )
        rows.append(
            {
                "event_subtype": subtype,
                "event_type": category,
                "label_ko": label,
                "source_ids": sources,
                "coverage_status": (
                    "PARTIAL_VERIFIED_SOURCE" if present else "COVERAGE_UNAVAILABLE"
                ),
                "source_operational": bool(live),
                "verified_subtype_events_present": present,
                "political_direction_mapping": None,
            }
        )
    return rows
