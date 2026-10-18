"""Execute only an uncredentialed, read-only, two-read REST research diagnostic."""
import json,time
from datetime import datetime,timezone
import httpx
from services.trading.ls_mnq_history import fetch_page,HistoryError
from services.trading.ls_mnq_ws_probe import read_demo_credentials,read_demo_token
from services.trading.bplus.work15.rest_research_pipeline import research_readiness

def main():
    try:
        k,s=read_demo_credentials()
        token=read_demo_token(k,s)
        if not token:raise ValueError("NO_DEMO_TOKEN")
        with httpx.Client(timeout=12,follow_redirects=False,trust_env=False) as client:
            first=fetch_page(client,token,"MNQZ26",None,"",180)["rows"]
            a=datetime.now(timezone.utc)
            time.sleep(15)
            second=fetch_page(client,token,"MNQZ26",None,"",180)["rows"]
            b=datetime.now(timezone.utc)
        output=research_readiness(first,second,first_at=a,second_at=b)
    except (ValueError,KeyError,TypeError,HistoryError,httpx.HTTPError):
        output={"status":"BLOCKED","reason":"RESEARCH_PIPELINE_READ_FAILED",
                "model_inference_executed":False,"execution_permitted":False}
    print(json.dumps(output,ensure_ascii=False))
    return 0 if output["status"]=="RESEARCH_INPUT_READY_NOT_MODEL_READY" else 1
if __name__=="__main__":raise SystemExit(main())
