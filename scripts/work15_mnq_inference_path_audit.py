"""Single read-only audit: LS OVC receiver -> Work15 journal -> frozen-model features.

Run with VM repository venv and sudo to read the active systemd service contexts.
Does not contact LS, restart services, generate orders or change any files.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
import hmac
import json
import sqlite3
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
CONTRACT = "MNQZ26"
UNITS = ("work15-ai.service", "work15-shadow-receiver.service")


def systemd(unit):
    def show(prop):
        r = subprocess.run(
            ["systemctl", "show", unit, "-p", prop, "--value"],
            text=True, capture_output=True, check=False, timeout=8,
        )
        return r.stdout.strip() if r.returncode == 0 else ""

    active, pid = show("ActiveState"), show("MainPID")
    result = {
        "active": active or "UNKNOWN",
        "sub_state": show("SubState"),
        "unit_file_state": show("UnitFileState"),
        "last_service_result": show("Result"),
        "pid_present": pid.isdigit() and int(pid) > 1,
    }
    if not result["pid_present"]:
        return result, {}, []
    path = Path("/proc") / pid
    try:
        raw = (path / "environ").read_bytes().split(b"\0")
        env = dict(x.split(b"=", 1) for x in raw if b"=" in x)
        args = (path / "cmdline").read_bytes().rstrip(b"\0").decode().split("\0")
    except (OSError, UnicodeError):
        result["process_access"] = "UNAVAILABLE"
        return result, {}, []
    result["process_access"] = "OK"
    return result, env, args


def option(args, name):
    return args[args.index(name) + 1] if name in args and args.index(name) + 1 < len(args) else None


def readonly_db(path):
    if not path or not Path(path).is_file():
        return None
    # No CREATE, PRAGMA journal_mode, writable DB connection or repair.
    return sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=5)


def parse_time(value):
    try:
        t = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return t.astimezone(timezone.utc) if t.tzinfo else None
    except (ValueError, TypeError, OverflowError):
        return None


def print_result(name, value):
    print(name + "=" + json.dumps(value, ensure_ascii=False, sort_keys=True, default=str), flush=True)


def main():
    units = {unit: systemd(unit) for unit in UNITS}
    ai, ai_env, ai_args = units[UNITS[0]]
    receiver, rx_env, rx_args = units[UNITS[1]]
    print_result("AI_SERVICE", ai)
    print_result("OVC_RECEIVER", receiver)
    print_result("FEED_INGEST_CONFIGURATION", {
        "ovc_primary_enabled": rx_env.get(b"WORK15_OVC_PRIMARY") == b"1",
        "receiver_ai_auth_configured": len(rx_env.get(b"WORK15_SERVICE_TOKEN", b"")) >= 32,
        "ai_auth_configured": len(ai_env.get(b"WORK15_SERVICE_TOKEN", b"")) >= 32,
        "matching_ai_receiver_tokens": (
            hmac.compare_digest(ai_env[b"WORK15_SERVICE_TOKEN"], rx_env[b"WORK15_SERVICE_TOKEN"])
            if b"WORK15_SERVICE_TOKEN" in ai_env and b"WORK15_SERVICE_TOKEN" in rx_env
            else None
        ),
        "receiver_targets_loopback_8765": True,  # Verified in repository receiver code only.
    })

    # This service's authoritative journal is the --db argument of its process.
    db_path = option(ai_args, "--db")
    if not db_path or not Path(db_path).name.startswith("work15_"):
        print_result("JOURNAL", {"status": "AI_DB_ARGUMENT_MISSING_OR_UNEXPECTED"})
        return
    conn = readonly_db(db_path)
    if conn is None:
        print_result("JOURNAL", {"status": "DATABASE_NOT_ACCESSIBLE"})
        return
    try:
        rows = conn.execute(
            "SELECT payload FROM entries WHERE key LIKE 'obs:%' ORDER BY seq"
        ).fetchall()
        infer_row = conn.execute(
            "SELECT payload FROM entries WHERE key LIKE 'infer:%' ORDER BY seq DESC LIMIT 1"
        ).fetchone()
        circuit_row = conn.execute(
            "SELECT value FROM state WHERE key='circuit'"
        ).fetchone()
    finally:
        conn.close()
    observations = []
    for row in rows:
        try:
            value = json.loads(row[0])
            if isinstance(value, dict):
                observations.append(value)
        except (ValueError, TypeError):
            continue
    bars = [r for r in observations
            if r.get("kind") == "bar" and r.get("contract") == CONTRACT]
    times = sorted(set(t for row in bars if (t := parse_time(row.get("start_at"))) is not None))
    et = ZoneInfo("America/New_York")
    days = sorted(set(t.astimezone(et).date().isoformat() for t in times))
    last = times[-1] if times else None
    current = datetime.now(timezone.utc)
    longest = latest = run = 0
    prior = None
    for t in times:
        run = run + 1 if prior is not None and t - prior == timedelta(minutes=1) else 1
        longest = max(longest, run)
        latest = run
        prior = t
    print_result("MODEL_BAR_READINESS", {
        "bar_count": len(bars),
        "distinct_et_days": len(days),
        "min_required_et_days": 21,
        "latest_et_day": days[-1] if days else None,
        "first_bar_utc": times[0].isoformat() if times else None,
        "last_bar_start_utc": last.isoformat() if last else None,
        "last_bar_age_seconds": int((current - (last + timedelta(minutes=1))).total_seconds()) if last else None,
        "longest_consecutive_minutes": longest,
        "latest_consecutive_minutes": latest,
        "reference_required_consecutive_minutes": 525,
        "fresh_bar_now": (0 <= (current - last - timedelta(minutes=1)).total_seconds() <= 120) if last else False,
        "counted_bars_have_live_source": all(r.get("source") == "LS_DEMO" for r in bars),
    })
    inferred = json.loads(infer_row[0]) if infer_row else {}
    print_result("MODEL_INFERENCE_JOURNAL", {
        "present": bool(infer_row),
        "model_direction": inferred.get("model_direction"),
        "decision_at": inferred.get("decision_at"),
        "circuit_reason": json.loads(circuit_row[0]).get("reason") if circuit_row else None,
    })

    if not times:
        print_result("HISTORICAL_ASOF_MODEL_DIAGNOSTIC", {"blockers": ["NO_BARS"]})
        return
    assets = option(ai_args, "--assets")
    case_override = option(ai_args, "--case")
    try:
        cases = json.loads((Path(assets) / "cases.json").read_text())
        cases = {r["id"]: r for r in cases}
        case_id = case_override or "w14_2025H2_linear_P_h240_net_selected"
        case = cases[case_id]
        from services.trading.bplus.work15.features import shadow_frame
        # Historical diagnostic only. Never label it a current live inference.
        # Use stored real receipts; do not generate/modify observations.
        asof = last + timedelta(minutes=1, seconds=90)
        _, blockers = shadow_frame(observations, asof, case, CONTRACT)
        print_result("HISTORICAL_ASOF_MODEL_DIAGNOSTIC", {
            "asof_utc": asof.isoformat(),
            "case_id": case_id,
            "status": "INPUT_READY_AT_HISTORICAL_ASOF" if not blockers else "INPUT_BLOCKED",
            "blockers": blockers,
            "not_live_inference": True,
        })
    except Exception as exc:
        print_result("HISTORICAL_ASOF_MODEL_DIAGNOSTIC", {
            "status": "OFFLINE_DIAGNOSTIC_UNAVAILABLE",
            "error_class": type(exc).__name__,
            "not_live_inference": True,
        })


if __name__ == "__main__":
    main()
