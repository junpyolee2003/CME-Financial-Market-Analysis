"""Read-only research preparation from repeated LS DEMO REST minute bars.

Does not call the production observation endpoint or infer without model features.
"""
from datetime import datetime,timezone
from services.trading.bplus.work15.rest_stability import compare_reads
from services.trading.bplus.work15.rest_observation_bridge import draft_unverified_observations

def research_readiness(first,second,*,first_at,second_at,contract="MNQZ26"):
    result=compare_reads(first,second,contract=contract,first_at=first_at,second_at=second_at)
    base={"mode":"RESEARCH_ONLY","execution_permitted":False,
          "provider_clock_verified":False,"roll_verified":False,
          "work15_production_admitted":False,"model_inference_executed":False}
    if result.get("status")!="RESEARCH_STABILITY_ONLY":
        return {**base,"status":"BLOCKED","reason":result.get("reason","NO_STABLE_COMPLETE_BARS"),
                "stable_count":result.get("stable_count",0)}
    draft=draft_unverified_observations(result,contract=contract,received_at=second_at)
    if draft.get("status")!="DRAFT_ONLY_NOT_SUBMITTED":
        return {**base,"status":"BLOCKED","reason":draft.get("reason","DRAFT_VALIDATION_FAILED")}
    starts=sorted(datetime.fromisoformat(b["start_at"]).astimezone(timezone.utc)
                  for b in draft["observations"])
    contiguous=all((b-a).total_seconds()==60 for a,b in zip(starts,starts[1:]))
    return {**base,"status":"RESEARCH_INPUT_READY_NOT_MODEL_READY",
            "candidate_bars":len(starts),"consecutive_bars":contiguous,
            "revised_count":len(result["revised_ends"]),
            "missing_count":len(result["missing_ends"]),
            "blockers":["UNATTESTED_PROVIDER_CLOCK","UNVERIFIED_CONTRACT_ROLL",
                        "PRIOR_20DAY_CONTEXT_NOT_LOADED","MODEL_FEATURE_READINESS_NOT_TESTED"],
            "latest_bar_start_at":starts[-1].isoformat()}
