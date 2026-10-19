"""Read-only PIT macro/news intake for Work15 research.

Reads locally supplied JSONL observations; does NOT imply a live provider feed
or certify historical data. Reuses Work15 validation, rejects missing receipt
provenance and avoids feeding unverified records to live model predictions.
"""
import argparse,json
from pathlib import Path
import pandas as pd
from services.trading.bplus.work15.features import SERIES,utc,validate_observation

def load_records(path,now,kind,max_bytes=16_000_000,max_rows=30000):
    p=Path(path)
    if not p.is_file():return [],["SOURCE_FILE_NOT_FOUND:"+kind]
    if p.stat().st_size>max_bytes:return [],["SOURCE_FILE_TOO_LARGE:"+kind]
    records=[];errors=[]
    with p.open(encoding="utf-8") as handle:
        for i,line in enumerate(handle,1):
            if i>max_rows:
                errors.append("ROW_LIMIT_EXCEEDED:"+kind);break
            if not line.strip():continue
            try:
                obj=json.loads(line)
                if not isinstance(obj,dict) or obj.get("kind")!=kind:
                    raise ValueError("KIND_MISMATCH")
                key,verified=validate_observation(obj,now)
                if utc(verified["received_at"])>utc(now):raise ValueError("FUTURE_RECEIPT")
                records.append((key,verified))
            except (ValueError,TypeError,KeyError,json.JSONDecodeError) as exc:
                errors.append(kind+":line_"+str(i)+":"+type(exc).__name__+":"+str(exc)[:60])
    return records,errors

def intake(macro_file,news_file,at):
    at=utc(at)
    macro,em=load_records(macro_file,at,"macro")
    news,en=load_records(news_file,at,"news")
    errors=em+en
    # No silent conflicting revision ID overwrite.
    keys={}
    for key,row in macro+news:
        if key in keys and keys[key]!=row:errors.append("CONFLICTING_OBSERVATION:"+key[:90])
        keys[key]=row
    if errors:
        return {"status":"BLOCKED","reason":"UNVERIFIED_OR_CONFLICTED_INPUT",
                "errors":errors[:15],"macro_count":0,"news_count":0,
                "execution_permitted":False,"research_only":True}
    macros=[v for v in keys.values() if v["kind"]=="macro" and utc(v["available_at"])<=at]
    news=[v for v in keys.values() if v["kind"]=="news" and utc(v["available_at"])<=at]
    coverage=sorted(set(v["series"] for v in macros))
    missing=sorted(set(SERIES)-set(coverage))
    news.sort(key=lambda v:(utc(v["available_at"]),v["channel"],str(v["message_id"])))
    macros.sort(key=lambda v:(utc(v["available_at"]),v["series"],v["observation_date"]))
    return {"status":"PIT_INTAKE_RESEARCH_ONLY" if not missing and news else "WAITING_FOR_VERIFIED_MACRO_NEWS",
            "asof_utc":at.isoformat(),"macro_count":len(macros),"news_count":len(news),
            "covered_macro_series":coverage,"missing_macro_series":missing,
            "latest_macro_available_at":max((utc(v["available_at"]).isoformat() for v in macros),default=None),
            "latest_news_available_at":max((utc(v["available_at"]).isoformat() for v in news),default=None),
            "verified_observations":macros+news,
            "execution_permitted":False,"research_only":True,
            "production_ready":False,"macro_news_live_collection_verified":False}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--macro-jsonl",required=True)
    p.add_argument("--news-jsonl",required=True)
    p.add_argument("--asof",required=True)
    a=p.parse_args()
    try:
        result=intake(a.macro_jsonl,a.news_jsonl,a.asof)
    except (ValueError,TypeError,OSError) as exc:
        result={"status":"BLOCKED","reason":"INPUT_AUDIT_FAILED","error_class":type(exc).__name__,
                "execution_permitted":False}
    result.pop("verified_observations",None)
    print(json.dumps(result,ensure_ascii=False))
if __name__=="__main__":main()
