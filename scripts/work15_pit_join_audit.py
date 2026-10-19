"""One-shot research-only join audit of staged MNQ features with PIT macro/news.

Do not run model inference, certify sources, change ledger, or place orders.
"""
import argparse,json
from scripts.work15_feature_audit import feature_audit
from scripts.work15_macro_news_intake import intake

def audit_join(macro_path,news_path,archive=None):
    from services.trading.ls_mnq_history import DEFAULT_ARCHIVE
    price=feature_audit(archive if archive is not None else DEFAULT_ARCHIVE)
    base={"execution_permitted":False,"production_ready":False,
          "model_inference_executed":False,"research_only":True}
    if price.get("status")!="RESEARCH_FEATURES_AUDITED_NOT_CERTIFIED":
        return {**base,"status":"BLOCKED","reason":"PRICE_FEATURE_AUDIT_NOT_READY",
                "price_status":price.get("status")}
    decision=price.get("latest_decision_at")
    if not decision:return {**base,"status":"BLOCKED","reason":"PRICE_DECISION_UNAVAILABLE"}
    aligned=intake(macro_path,news_path,decision)
    record_count=len(aligned.get("verified_observations",[]))
    return {**base,"status":"RESEARCH_PIT_JOIN_INPUT_READY" if
            price.get("research_feature_ready") and
            aligned.get("status")=="PIT_INTAKE_RESEARCH_ONLY" else "RESEARCH_PIT_JOIN_BLOCKED",
            "price_decision_at":decision,"price_source_rows":price.get("source_rows"),
            "price_warm_15m_rows":price.get("warm_15m_decision_rows"),
            "price_20day_rows":price.get("rows_with_20day_context"),
            "macro_news_status":aligned.get("status"),
            "macro_news_observations_asof":record_count,
            "macro_series_missing":aligned.get("missing_macro_series"),
            "macro_count":aligned.get("macro_count"),
            "news_count":aligned.get("news_count"),
            "errors":aligned.get("errors",[])[:10],
            "collection_live_verified":False,
            "historical_pit_input_passed":aligned.get("status")=="PIT_INTAKE_RESEARCH_ONLY"}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--macro-jsonl",required=True)
    p.add_argument("--news-jsonl",required=True)
    p.add_argument("--archive",default=None)
    a=p.parse_args()
    print(json.dumps(audit_join(a.macro_jsonl,a.news_jsonl,a.archive),ensure_ascii=False,indent=2))
if __name__=="__main__":main()
