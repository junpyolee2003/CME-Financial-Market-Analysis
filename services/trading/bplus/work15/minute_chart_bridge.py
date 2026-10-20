"""Conservative 1m OVC / o3103 comparison. No trading or automatic provenance promotion."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from services.trading.bplus.integration.ls_research import normalize_ls

KEYS=("open","high","low","close","volume")

def crosscheck(candidate, chart_rows, *, contract, received_at, max_age_seconds=60):
    """Compare matching normalized chart bar; return unverified evidence, never a Work15 observation."""
    def blocked(reason):
        return {"status":"BLOCKED","reason":reason,"execution_permitted":False}
    if not isinstance(candidate,dict) or candidate.get("status")!="UNCERTIFIED_CANDIDATE":
        return blocked("NO_STREAM_CANDIDATE")
    if candidate.get("contract")!=contract:
        return blocked("CONTRACT_MISMATCH")
    if received_at.tzinfo is None:
        return blocked("NAIVE_RECEIPT")
    received_at=received_at.astimezone(timezone.utc)
    end=datetime.fromisoformat(candidate["end_at"]).astimezone(timezone.utc)
    if max_age_seconds not in (60,120):return blocked('INVALID_DIAGNOSTIC_WINDOW')
    if not 0<=(received_at-end).total_seconds()<=max_age_seconds:
        return blocked("NONCONTEMPORANEOUS_CHART")
    if len(chart_rows)>180 or not isinstance(chart_rows,list):
        return blocked("INVALID_CHART")
    # o3103 may include its in-progress newest candle. Normalize only the
    # targeted completed minute; never treat a future row as completed.
    from services.trading.bplus.evidence.clock_alignment import hypothesis_close
    records=[]
    for r in chart_rows:
        label=r["local_date"]+r["local_time"]
        label_end=hypothesis_close(label,zone="America/Chicago",bar_label="END")
        if label_end!=end:
            continue
        records.append({"symbol":contract,"provider_local_label":label,
                        "source_received_at_utc":received_at.isoformat(),
                        **{k:r[k] for k in KEYS}})
    if len(records)!=1:
        return blocked("TARGET_COMPLETED_BAR_MISSING_OR_DUPLICATED")
    try:
        normalized=normalize_ls(records,contract=contract,asof=received_at.isoformat())
        rows=[r for r in normalized["rows"] if r["bar_closed_at_utc"]==end.isoformat()]
        if normalized["quarantined"] or len(rows)!=1:
            return blocked("UNRESOLVED_CHART_CLOCK_OR_ROW")
        row=rows[0]
        differences={k: {"ovc":candidate[k],"chart":row[k]} for k in KEYS
                     if Decimal(str(row[k]))!=Decimal(str(candidate[k]))}
        if differences:
            # Determine whether this stream candle matches an adjacent chart
            # candle under the same UNATTESTED Chicago-END hypothesis.
            # This is diagnostic evidence, never a basis to relabel or admit.
            adjacency={}
            for shift in (-1,1):
                expected=end+timedelta(minutes=shift)
                aligned=[]
                for neighbor in chart_rows:
                    try:
                        label=neighbor['local_date']+neighbor['local_time']
                        at=hypothesis_close(label,zone='America/Chicago',bar_label='END')
                        if at==expected:aligned.append(neighbor)
                    except (KeyError,ValueError,TypeError):
                        continue
                if len(aligned)!=1:
                    adjacency[str(shift)]={'available':False,'exact_fields':0}
                    continue
                n=aligned[0]
                matching=[k for k in KEYS if Decimal(str(candidate[k]))==Decimal(str(n[k]))]
                adjacency[str(shift)]={'available':True,
                    'exact_fields':len(matching),
                    'exact_ohlcv_match':len(matching)==len(KEYS)}
            ovc_volume=Decimal(str(candidate['volume']))
            chart_volume=Decimal(str(row['volume']))
            price_fields=[k for k in ('open','high','low','close') if k in differences]
            classification=('PRICE_AND_VOLUME_MISMATCH' if price_fields and 'volume' in differences
                            else 'PRICE_MISMATCH' if price_fields else 'VOLUME_ONLY_MISMATCH')
            return {"status":"BLOCKED","reason":"OVC_CHART_OHLCV_MISMATCH",
                    "contract":contract,"bar_close_time_utc":end.isoformat(),
                    "differences":differences,
                    "comparison_class":classification,
                    "neighbor_chart_alignment":adjacency,
                    "volume_delta_chart_minus_ovc":str(chart_volume-ovc_volume),
                    "diagnostic_window_seconds":max_age_seconds,
                    "execution_permitted":False}
        return {"status":"MATCHED_RESEARCH_ONLY","contract":contract,
                "bar_close_time_utc":end.isoformat(),
                "chart_clock_policy":row["clock_policy"],
                "official_clock_attested":False,
                "provider_clock_verified":False,"roll_verified":False,
                "execution_permitted":False}
    except (ValueError,KeyError,TypeError,OverflowError):
        return blocked("CHART_PARSE_OR_CLOCK_FAILED")
