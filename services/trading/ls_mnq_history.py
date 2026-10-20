"""Bounded, READ-ONLY LS DEMO MNQ o3103 historical 1-minute discovery.

This collector NEVER contacts an account/order endpoint, never uses live keys,
and never promotes local exchange timestamps to verified UTC bar closes.
Data stays in an ignored SQLite *staging* archive until clock/session semantics
and contract history coverage are independently verified.
"""
from __future__ import annotations

import argparse
from contextlib import closing, contextmanager
from datetime import datetime, timezone, timedelta
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
import time

import httpx

from .data import CONTRACT
from .ls_auth_probe import TOKEN_URL, read_demo_credentials

TR = "o3103"
CHART_URL = "https://openapi.ls-sec.co.kr:8080/overseas-futureoption/chart"
DEFAULT_ARCHIVE = Path("data/runtime/competition2026/ls_mnq_history_staging.sqlite3")
OK_CODES = {"0", "0000", "00000"}
MAX_PAGES = 100
MAX_PAGE_SIZE = 180
MIN_PACE_SECONDS = 1.1
DATE = re.compile(r"^[0-9]{8}$")
CLOCK = re.compile(r"^[0-9]{6}$")


class HistoryError(ValueError):
    """Public fixed-code failure. Do not interpolate broker response bodies."""


def _cursor_part(value, width: int) -> str:
    value = str(value or "").strip()
    if not value or value == "0" * width:
        return ""
    if not value.isascii() or not value.isdigit() or len(value) != width:
        raise HistoryError("MALFORMED_CONTINUATION_CURSOR")
    return value


def _local_clock(date_value, time_value) -> tuple[str, str]:
    day = str(date_value or "").strip()
    clock = str(time_value or "").strip()
    if not DATE.fullmatch(day) or not CLOCK.fullmatch(clock):
        raise HistoryError("INVALID_EXCHANGE_LOCAL_CLOCK")
    try:
        datetime.strptime(day + clock, "%Y%m%d%H%M%S")
    except ValueError as exc:
        raise HistoryError("INVALID_EXCHANGE_LOCAL_CLOCK") from exc
    if clock[-2:] != "00":
        raise HistoryError("NON_MINUTE_EXCHANGE_CLOCK")
    return day, clock


def _number(value, *, positive=False, integer=False) -> str:
    try:
        result = Decimal(str(value).strip())
    except (InvalidOperation, ValueError, AttributeError) as exc:
        raise HistoryError("INVALID_CHART_NUMBER") from exc
    if not result.is_finite() or (positive and result <= 0) or (not positive and result < 0):
        raise HistoryError("INVALID_CHART_NUMBER")
    if integer and result != result.to_integral_value():
        raise HistoryError("INVALID_CHART_VOLUME")
    # Canonical decimals avoid false revisions from e.g. "30000" vs "30000.00".
    return format(result.normalize(), "f")


def _bar_values_equal(first: tuple[str, ...], second: tuple[str, ...]) -> bool:
    """Compare historic values numerically without changing stored first-seen data."""
    return all(Decimal(a) == Decimal(b) for a, b in zip(first, second))


def _variant_hash(values: tuple[str, ...]) -> str:
    canonical = [format(Decimal(v).normalize(), "f") for v in values]
    return sha256(json.dumps(canonical, separators=(",", ":")).encode("utf-8")).hexdigest()


BAR_FIELDS = ("open", "high", "low", "close", "volume")


def normalize_rows(rows: object) -> list[dict]:
    if not isinstance(rows, list) or len(rows) > MAX_PAGE_SIZE:
        raise HistoryError("INVALID_CHART_ROWS")
    seen = {}
    for row in rows:
        if not isinstance(row, dict):
            raise HistoryError("INVALID_CHART_ROW")
        day, clock = _local_clock(row.get("date"), row.get("time"))
        record = {"local_date": day, "local_time": clock}
        for key in ("open", "high", "low", "close"):
            record[key] = _number(row.get(key), positive=True)
            # MNQ prices are multiples of the 0.25-point contract tick.
            if Decimal(record[key]) % Decimal("0.25"):
                raise HistoryError("MNQ_TICK_ALIGNMENT_FAILED")
        record["volume"] = _number(row.get("volume"), integer=True)
        if not (Decimal(record["low"]) <= min(Decimal(record["open"]), Decimal(record["close"]))
                and Decimal(record["high"]) >= max(Decimal(record["open"]), Decimal(record["close"]))
                and Decimal(record["high"]) >= Decimal(record["low"])):
            raise HistoryError("INCONSISTENT_OHLC")
        key = (day, clock)
        if key in seen and seen[key] != record:
            raise HistoryError("CONFLICTING_WITHIN_PAGE_BAR")
        seen[key] = record
    return [seen[k] for k in sorted(seen)]


def parse_page(payload: object, headers: httpx.Headers, symbol: str) -> dict:
    if not isinstance(payload, dict):
        raise HistoryError("INVALID_CHART_RESPONSE")
    code = str(payload.get("rsp_cd", "0")).strip()
    if code not in OK_CODES:
        # Do not pass through broker message/error body or account information.
        raise HistoryError("BROKER_REJECTED_CHART")
    head, rows = payload.get("o3103OutBlock"), payload.get("o3103OutBlock1")
    if not isinstance(head, dict) or str(head.get("shcode", "")).strip().upper() != symbol:
        raise HistoryError("CHART_CONTRACT_MISMATCH")
    records = normalize_rows(rows)
    day = _cursor_part(head.get("cts_date"), 8)
    clock = _cursor_part(head.get("cts_time"), 6)
    if bool(day) != bool(clock):
        raise HistoryError("INCOMPLETE_CONTINUATION_CURSOR")
    if day:
        _local_clock(day, clock)
    header_flag = headers.get("tr_cont", "").strip().upper()
    if header_flag not in ("", "N", "Y"):
        raise HistoryError("INVALID_CONTINUATION_HEADER")
    header_key = headers.get("tr_cont_key", "").strip()
    if len(header_key) > 18 or any(ord(c) < 32 or ord(c) > 126 for c in header_key):
        raise HistoryError("INVALID_CONTINUATION_KEY")
    # Body cursor is the historical series cursor. A header Y without it
    # cannot be safely reconstructed, even if a tr_cont_key is available.
    if header_flag == "Y" and not day:
        raise HistoryError("CONTINUATION_CURSOR_REQUIRED")
    # Official o3103 defines timediff as a numeric "time difference" field.
    # Record it verbatim for provenance, NEVER infer a timezone or UTC offset.
    timediff = head.get("timediff")
    if timediff is not None and str(timediff).strip():
        try:
            diff_value = Decimal(str(timediff).strip())
        except (InvalidOperation, ValueError) as exc:
            raise HistoryError("INVALID_PROVIDER_TIMEDIFF") from exc
        if not diff_value.is_finite() or abs(diff_value) >= 10000:
            raise HistoryError("INVALID_PROVIDER_TIMEDIFF")
        timediff = format(diff_value.normalize(), "f")
    else:
        timediff = None
    return {"rows": records, "next_cursor": (day, clock) if day else None,
            "header_flag": header_flag, "header_key": header_key,
            "provider_timediff": timediff}


class StagingArchive:
    """Immutable first-seen rows + quarantined alternative versions, in-place migration.

    Existing 2026-10-15 SQLite staging files are preserved. No variant is
    automatically promoted to research data. A corrected/unfinished candle
    may differ, but that is not enough evidence to pick the right version.
    """

    contract_pattern = CONTRACT  # Execution symbol policy elsewhere is unchanged.

    @contextmanager
    def _connect(self):
        # sqlite3.Connection.__exit__ commits but does not close a connection.
        with closing(sqlite3.connect(self.path, timeout=15.0)) as db:
            db.execute("PRAGMA synchronous=FULL")
            with db:
                yield db

    def _record_page_evidence(self, db, evidence):
        if evidence is not None:
            raise HistoryError("PAGE_EVIDENCE_REQUIRES_ANALYSIS_ARCHIVE")

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS raw_bars(
                contract TEXT NOT NULL, interval_minutes INTEGER NOT NULL,
                local_date TEXT NOT NULL, local_time TEXT NOT NULL,
                o TEXT NOT NULL, h TEXT NOT NULL, l TEXT NOT NULL, c TEXT NOT NULL,
                volume TEXT NOT NULL, received_utc TEXT NOT NULL,
                PRIMARY KEY(contract, interval_minutes, local_date, local_time))""")
            db.execute("""CREATE TABLE IF NOT EXISTS retrieval_pages(
                contract TEXT NOT NULL, interval_minutes INTEGER NOT NULL,
                requested_at_utc TEXT NOT NULL, count INTEGER NOT NULL,
                earliest_local TEXT, latest_local TEXT,
                cursor_available INTEGER NOT NULL, PRIMARY KEY(contract,interval_minutes,requested_at_utc))""")
            # Forward-compatible, additive SQLite migration; existing 4,502 bars untouched.
            columns = {row[1] for row in db.execute("PRAGMA table_info(retrieval_pages)")}
            if "provider_timediff" not in columns:
                db.execute("ALTER TABLE retrieval_pages ADD COLUMN provider_timediff TEXT")
            db.execute("""CREATE TABLE IF NOT EXISTS history_checkpoints(
                contract TEXT NOT NULL, interval_minutes INTEGER NOT NULL,
                state TEXT NOT NULL, cursor_date TEXT, cursor_time TEXT,
                header_key TEXT, oldest_local TEXT, pages_committed INTEGER NOT NULL,
                updated_utc TEXT NOT NULL,
                PRIMARY KEY(contract,interval_minutes))""")
            db.execute("""CREATE TABLE IF NOT EXISTS bar_revisions(
                contract TEXT NOT NULL, interval_minutes INTEGER NOT NULL,
                local_date TEXT NOT NULL, local_time TEXT NOT NULL,
                variant_hash TEXT NOT NULL,
                o TEXT NOT NULL, h TEXT NOT NULL, l TEXT NOT NULL, c TEXT NOT NULL,
                volume TEXT NOT NULL, changed_fields TEXT NOT NULL,
                first_seen_utc TEXT NOT NULL, last_seen_utc TEXT NOT NULL,
                observations INTEGER NOT NULL,
                PRIMARY KEY(contract, interval_minutes, local_date, local_time, variant_hash))""")

    def load_checkpoint(self, contract: str) -> dict:
        """Return local cursor state; never print the opaque continuation header."""
        if not self.contract_pattern.fullmatch(contract):
            raise HistoryError("INVALID_HISTORY_CONTRACT")
        with self._connect() as db:
            row = db.execute(
                """SELECT state,cursor_date,cursor_time,header_key,oldest_local,pages_committed
                   FROM history_checkpoints WHERE contract=? AND interval_minutes=1""",
                (contract,)).fetchone()
        if row is None:
            raise HistoryError("NO_STORED_BACKFILL_CHECKPOINT")
        state, date, clock, header, oldest, pages = row
        if state != "ACTIVE":
            raise HistoryError("BACKFILL_CURSOR_EXHAUSTED")
        try:
            _local_clock(date, clock)
            _local_clock(oldest[:8], oldest[8:])
        except (ValueError, TypeError, HistoryError) as exc:
            raise HistoryError("INVALID_STORED_CHECKPOINT") from exc
        if not isinstance(header, str) or len(header) > 18 or any(
            ord(c) < 32 or ord(c) > 126 for c in header
        ) or not isinstance(pages, int) or pages < 1:
            raise HistoryError("INVALID_STORED_CHECKPOINT")
        return {"cursor": (date, clock), "header_key": header,
                "oldest_local": oldest, "pages_committed": pages}

    def checkpoint_status(self, contract: str) -> str:
        if not self.contract_pattern.fullmatch(contract):
            raise HistoryError("INVALID_HISTORY_CONTRACT")
        with self._connect() as db:
            found = db.execute(
                "SELECT state FROM history_checkpoints WHERE contract=? AND interval_minutes=1",
                (contract,)).fetchone()
        return found[0] if found else "NOT_CAPTURED"

    def append_page(self, contract: str, rows: list[dict],
                    next_cursor, received_utc: str, provider_timediff=None,
                    *, checkpoint=None, page_evidence=None) -> dict:
        """Atomically stage a page; immutable originals and all revisions survive.

        A conflicting bar does NOT truncate the history backfill. It is kept
        separately with a revision hash and changed-field names for forensics.
        Fatal response/contract/pagination errors still stop safely.
        """
        if not self.contract_pattern.fullmatch(contract):
            raise HistoryError("INVALID_HISTORY_CONTRACT")
        added = duplicates = revisions = new_variants = 0
        with self._connect() as db:
            for r in rows:
                key = (contract, 1, r["local_date"], r["local_time"])
                values = tuple(r[k] for k in BAR_FIELDS)
                old = db.execute(
                    "SELECT o,h,l,c,volume FROM raw_bars WHERE contract=? AND interval_minutes=? AND local_date=? AND local_time=?",
                    key).fetchone()
                if old is None:
                    db.execute("INSERT INTO raw_bars VALUES(?,?,?,?,?,?,?,?,?,?)",
                               (*key, *values, received_utc))
                    added += 1
                elif _bar_values_equal(tuple(old), values):
                    duplicates += 1
                else:
                    changed = [field for field, a, b in zip(BAR_FIELDS, old, values)
                               if Decimal(a) != Decimal(b)]
                    digest = _variant_hash(values)
                    old_revision = db.execute(
                        """SELECT observations FROM bar_revisions
                           WHERE contract=? AND interval_minutes=? AND local_date=? AND local_time=?
                           AND variant_hash=?""", (*key, digest)).fetchone()
                    if old_revision is None:
                        db.execute(
                            """INSERT INTO bar_revisions
                               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                            (*key, digest, *values, json.dumps(changed),
                             received_utc, received_utc, 1))
                        new_variants += 1
                    else:
                        db.execute(
                            """UPDATE bar_revisions SET last_seen_utc=?,
                               observations=observations+1
                               WHERE contract=? AND interval_minutes=? AND local_date=? AND local_time=?
                               AND variant_hash=?""",
                            (received_utc, *key, digest))
                    revisions += 1
            db.execute("""INSERT INTO retrieval_pages
                        (contract, interval_minutes, requested_at_utc, count,
                         earliest_local, latest_local, cursor_available, provider_timediff)
                        VALUES(?,?,?,?,?,?,?,?)""",
                       (contract, 1, received_utc, len(rows),
                        rows[0]["local_date"] + rows[0]["local_time"] if rows else None,
                        rows[-1]["local_date"] + rows[-1]["local_time"] if rows else None,
                        int(next_cursor is not None), provider_timediff))
            if checkpoint is not None:
                # Commit the page and continuation atomically. On interruption the
                # last committed page remains restartable; never invent a cursor.
                header_key, oldest_local, pages_committed = checkpoint
                state = "ACTIVE" if next_cursor else "EXHAUSTED"
                db.execute(
                    """INSERT INTO history_checkpoints VALUES(?,?,?,?,?,?,?,?,?)
                       ON CONFLICT(contract,interval_minutes) DO UPDATE SET
                       state=excluded.state,cursor_date=excluded.cursor_date,
                       cursor_time=excluded.cursor_time,header_key=excluded.header_key,
                       oldest_local=excluded.oldest_local,
                       pages_committed=excluded.pages_committed,
                       updated_utc=excluded.updated_utc""",
                    (contract, 1, state,
                     next_cursor[0] if next_cursor else None,
                     next_cursor[1] if next_cursor else None,
                     header_key if next_cursor else None, oldest_local,
                     pages_committed, received_utc))
            self._record_page_evidence(db, page_evidence)
        return {"new_rows": added, "overlapping_rows": duplicates,
                "quarantined_revision_observations": revisions,
                "new_revision_variants": new_variants}

    def summary(self, contract: str) -> dict:
        if not self.contract_pattern.fullmatch(contract):
            raise HistoryError("INVALID_HISTORY_CONTRACT")
        with self._connect() as db:
            count, start, end, days = db.execute(
                """SELECT COUNT(*), MIN(local_date||local_time), MAX(local_date||local_time),
                   COUNT(DISTINCT local_date) FROM raw_bars
                   WHERE contract=? AND interval_minutes=1""", (contract,)).fetchone()
            variants, observations = db.execute(
                """SELECT COUNT(*), COALESCE(SUM(observations), 0) FROM bar_revisions
                   WHERE contract=? AND interval_minutes=1""", (contract,)).fetchone()
            conflicted_count = db.execute(
                """SELECT COUNT(*) FROM (
                   SELECT 1 FROM bar_revisions WHERE contract=? AND interval_minutes=1
                   GROUP BY local_date,local_time)""", (contract,)).fetchone()[0]
            provider_diffs = [r[0] for r in db.execute(
                """SELECT DISTINCT provider_timediff FROM retrieval_pages
                   WHERE contract=? AND interval_minutes=1 AND provider_timediff IS NOT NULL
                   ORDER BY provider_timediff LIMIT 12""", (contract,))]
            sample = db.execute(
                """SELECT local_date||local_time, changed_fields, observations
                   FROM bar_revisions WHERE contract=? AND interval_minutes=1
                   ORDER BY last_seen_utc DESC, local_date DESC, local_time DESC
                   LIMIT 5""", (contract,)).fetchall()
        return {
            "contract": contract, "staged_unique_1m_bars": count,
            "earliest_exchange_local": start, "latest_exchange_local": end,
            "distinct_local_dates": days,
            "unresolved_conflicted_bars": conflicted_count,
            "quarantined_revision_variants": variants,
            "quarantined_revision_observations_total": observations,
            "recent_revision_examples": [
                {"exchange_local": t, "changed_fields": json.loads(changed),
                 "observations": n} for t, changed, n in sample],
            "original_bars_immutable": True,
            "revisions_quarantined_from_training": True,
            "provider_timediff_values_uninterpreted": provider_diffs,
            "backfill_checkpoint_state": self.checkpoint_status(contract),
            "timestamp_timezone_verified": False,
            "bar_close_semantics_verified": False,
            "session_calendar_verified": False, "research_ready": False,
            "execution_permitted": False, "source": "LS_DEMO_O3103_READ_ONLY"}


def _oauth(client: httpx.Client, appkey: str, secret: str) -> str:
    if not appkey or not secret:
        raise HistoryError("MISSING_DEMO_CREDENTIALS")
    try:
        response = client.post(
            TOKEN_URL,
            data={"grant_type": "client_credentials", "appkey": appkey,
                  "appsecretkey": secret, "scope": "oob"},
            headers={"content-type": "application/x-www-form-urlencoded"})
        if response.status_code != 200:
            raise HistoryError("DEMO_AUTH_FAILED")
        parsed = response.json()
    except (httpx.RequestError, ValueError) as exc:
        if isinstance(exc, HistoryError):
            raise
        raise HistoryError("DEMO_AUTH_FAILED") from exc
    token = parsed.get("access_token") if isinstance(parsed, dict) else None
    if not isinstance(token, str) or not token:
        raise HistoryError("DEMO_TOKEN_MISSING")
    return token


def fetch_page(client: httpx.Client, token: str, symbol: str,
               cursor: tuple[str, str] | None, header_key: str, readcnt: int) -> dict:
    if not CONTRACT.fullmatch(symbol) or not (1 <= readcnt <= MAX_PAGE_SIZE):
        raise HistoryError("INVALID_CHART_REQUEST")
    try:
        response = client.post(
            CHART_URL,
            headers={"authorization": "Bearer " + token, "content-type": "application/json; charset=UTF-8",
                     "tr_cd": TR, "tr_cont": "Y" if cursor else "N", "tr_cont_key": header_key if cursor else ""},
            json={"o3103InBlock": {"shcode": symbol, "ncnt": 1, "readcnt": readcnt,
                                   "cts_date": cursor[0] if cursor else "",
                                   "cts_time": cursor[1] if cursor else ""}})
        if response.status_code != 200:
            status = response.status_code
            if status == 429:
                raise HistoryError("CHART_HTTP_429_RATE_LIMIT")
            if status in (401, 403):
                raise HistoryError("CHART_HTTP_AUTH_REJECTED")
            if 500 <= status <= 599:
                raise HistoryError("CHART_HTTP_5XX_SERVER")
            raise HistoryError("CHART_HTTP_OTHER_STATUS")
        parsed = response.json()
        return parse_page(parsed, response.headers, symbol)
    except (httpx.RequestError, ValueError) as exc:
        if isinstance(exc, HistoryError):
            raise
        raise HistoryError("CHART_TRANSPORT_OR_JSON_ERROR") from exc


def collect(client: httpx.Client, token: str, symbol: str, archive: StagingArchive,
            *, max_pages: int = 3, readcnt: int = 180, pace_seconds: float = MIN_PACE_SECONDS,
            sleep=time.sleep, clock=lambda: datetime.now(timezone.utc),
            resume_backfill: bool = False, research_settlement_seconds: int = 0) -> dict:
    if not CONTRACT.fullmatch(symbol) or not 1 <= max_pages <= MAX_PAGES or not 1 <= readcnt <= MAX_PAGE_SIZE:
        raise HistoryError("INVALID_COLLECTION_LIMITS")
    if pace_seconds < MIN_PACE_SECONDS:
        raise HistoryError("RATE_LIMIT_TOO_FAST")
    if not 0 <= research_settlement_seconds <= 3600:
        raise HistoryError("INVALID_SETTLEMENT_WINDOW")
    # Routine latest-first refresh must never silently discard a deeper
    # continuation watermark captured by earlier backfill batches.
    capture_checkpoint = resume_backfill or archive.checkpoint_status(symbol) == "NOT_CAPTURED"
    if resume_backfill:
        checkpoint = archive.load_checkpoint(symbol)
        cursor = checkpoint["cursor"]
        header_key = checkpoint["header_key"]
        older_than = checkpoint["oldest_local"]
        previous_pages = checkpoint["pages_committed"]
    else:
        cursor, header_key, older_than, previous_pages = None, "", None, 0
    seen_cursors = set()
    pages = new = overlaps = quarantined = new_variants = 0
    skipped_unsettled = 0
    stop_reason = "PAGE_LIMIT_REACHED"
    for page_no in range(max_pages):
        if page_no:
            sleep(pace_seconds)
        # Retry only transient HTTP responses; never retry auth/4xx or data-integrity errors.
        for attempt in range(3):
            try:
                page = fetch_page(client, token, symbol, cursor, header_key, readcnt)
                break
            except HistoryError as exc:
                if str(exc) not in ("CHART_HTTP_429_RATE_LIMIT", "CHART_HTTP_5XX_SERVER") or attempt == 2:
                    raise
                sleep(3 * (2 ** attempt))
        rows = page["rows"]
        if not rows:
            stop_reason = "EMPTY_HISTORY_PAGE"
            break
        oldest = rows[0]["local_date"] + rows[0]["local_time"]
        if older_than is not None and oldest >= older_than:
            raise HistoryError("HISTORY_CURSOR_NOT_MOVING_BACKWARD")
        # A server returning the same cursor or moving forward cannot backfill safely.
        next_cursor = page["next_cursor"]
        if next_cursor and (next_cursor == cursor or next_cursor in seen_cursors):
            raise HistoryError("REPEATED_HISTORY_CURSOR")
        receipt = clock().astimezone(timezone.utc)
        stage_rows = rows
        if research_settlement_seconds:
            # Conservative Chicago-END research hypothesis only. Never certify
            # provider clock semantics from this assumption. A last-minute
            # mutable chart cannot become immutable history by default.
            from zoneinfo import ZoneInfo
            cutoff = receipt - timedelta(seconds=research_settlement_seconds)
            stage_rows = []
            for row in rows:
                local = datetime.strptime(row['local_date']+row['local_time'], '%Y%m%d%H%M%S')
                end = local.replace(tzinfo=ZoneInfo('America/Chicago')).astimezone(timezone.utc)
                if end > cutoff:
                    skipped_unsettled += 1
                else:
                    stage_rows.append(row)
        stamp = receipt.isoformat()
        counts = archive.append_page(
            symbol, stage_rows, next_cursor, stamp,
            provider_timediff=page["provider_timediff"],
            checkpoint=((page["header_key"], oldest, previous_pages + pages + 1)
                        if capture_checkpoint else None))
        new += counts["new_rows"]
        overlaps += counts["overlapping_rows"]
        quarantined += counts["quarantined_revision_observations"]
        new_variants += counts["new_revision_variants"]
        pages += 1
        if not next_cursor:
            stop_reason = "NO_FURTHER_CURSOR_RETURNED"
            break
        seen_cursors.add(next_cursor)
        cursor, header_key, older_than = next_cursor, page["header_key"], oldest
    summary = archive.summary(symbol)
    return {
        "status": ("STAGED_WITH_QUARANTINED_REVISIONS"
                   if summary["unresolved_conflicted_bars"] else "STAGED_UNVERIFIED_TIME_BASIS"),
        "pages_received": pages,
        "skipped_unsettled_recent_rows": skipped_unsettled,
        "new_rows": new, "overlapping_rows": overlaps,
        "quarantined_revision_observations_this_run": quarantined,
        "new_revision_variants_this_run": new_variants,
        "stop_reason": stop_reason,
        "history_depth_limit_verified": False,
        "collection_mode": "RESUMED_BACKFILL" if resume_backfill else "LATEST_FIRST",
        "checkpoint_updated_this_run": capture_checkpoint and pages > 0,
        **summary}


def run(*, symbol="MNQZ26", max_pages=3, readcnt=180, path=DEFAULT_ARCHIVE,
        resume_backfill=False) -> dict:
    if not CONTRACT.fullmatch(symbol) or max_pages not in range(1, MAX_PAGES + 1):
        raise HistoryError("INVALID_COLLECTION_LIMITS")
    key, secret = read_demo_credentials()
    archive = StagingArchive(Path(path))
    with httpx.Client(timeout=15, follow_redirects=False) as client:
        token = _oauth(client, key, secret)
        return collect(client, token, symbol, archive, max_pages=max_pages,
                       readcnt=readcnt, resume_backfill=resume_backfill)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="LS DEMO o3103 minute history; READ ONLY, staged for time-basis verification")
    parser.add_argument("--contract", default="MNQZ26")
    parser.add_argument("--max-pages", type=int, default=3)
    parser.add_argument("--page-size", type=int, default=180)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--inspect-only", action="store_true",
                      help="offline staging summary; no network or authentication")
    mode.add_argument("--resume-backfill", action="store_true",
                      help="continue from atomically persisted page cursor; never guess legacy cursor")
    args = parser.parse_args(argv)
    if not CONTRACT.fullmatch(args.contract):
        parser.error("expected exact MNQ month contract")
    try:
        if args.inspect_only:
            result = StagingArchive(DEFAULT_ARCHIVE).summary(args.contract)
        else:
            result = run(symbol=args.contract, max_pages=args.max_pages,
                         readcnt=args.page_size, resume_backfill=args.resume_backfill)
    except HistoryError as exc:
        result = {"status": "STOPPED_SAFELY", "reason": str(exc), "execution_permitted": False,
                  "staging_preserved": True}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("status") in (
        "STAGED_UNVERIFIED_TIME_BASIS", "STAGED_WITH_QUARANTINED_REVISIONS"
    ) or args.inspect_only else 1


if __name__ == "__main__":
    raise SystemExit(main())
