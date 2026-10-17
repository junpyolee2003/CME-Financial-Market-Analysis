"""Freeze all exposed MNQ time identities and an unapproved evaluation plan.

No market/account requests; this is preparation, not independent observations.
"""
import argparse,json,gzip,hashlib,sys
from pathlib import Path
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.s5_preregister import build_policy
from services.trading.bplus.quant.s5_evidence import canonical_hash,evaluate_forward_capture


def prepare(package,out,commit,raw):
    out.mkdir(parents=True,exist_ok=False)
    from services.trading.bplus.w1.models import validate_study
    validate_study(package/'study')
    import sqlite3
    from services.axis2_stage1.market_qa import close_utc
    with sqlite3.connect('file:'+str(raw.resolve())+'?mode=ro',uri=True) as db:
        labels=db.execute("SELECT local_date,local_time FROM raw_bars WHERE contract='MNQZ26' AND interval_minutes=1 ORDER BY local_date,local_time").fetchall()
    ids=sorted({'CME:MNQZ26:'+close_utc(d+t).isoformat() for d,t in labels})
    (out/'exposure_index.json').write_text(json.dumps(ids)+'\n')
    artifacts={}
    for label in ('models','features','risk','strategy','protocol'):
        if label=='models':value={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((package/'study/models').glob('*.json'))}
        elif label=='features':value={'strict_forward_receipt':'MEASURED_RECEIPT_REQUIRED','retrospective_backfill_allowed':False,'scope':'MNQ_SINGLE_CONTRACT_ONLY','source_sha256':hashlib.sha256((ROOT/'services/trading/bplus/quant/core_ml/portable.py').read_bytes()).hexdigest()}
        elif label in ('risk','strategy'):
            source=ROOT/('services/trading/bplus/policy.py' if label=='risk' else 'services/trading/bplus/engine.py');value={'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'execution_permitted':False}
        else:value={'version':'s04.forward.protocol.v1','horizons_minutes':[5,15,60],'cost_multiples':[1,2,4],
            'tuning_on_forward':False,'predictions_before_outcomes':True,'labels_after_maturity':True,
            'minimum_observations_for_profitability_approval':None,'automatic_approval':False,
            'required_independent_custody':True,'old_966_and_R1_2325_independent':False,
            'exposure_identity':'CME:exact_contract:UTC_close_no_provider_alias','source_clock_and_calendar_attestation_required':True,'entire_raw_exposure_sha256':hashlib.sha256(raw.read_bytes()).hexdigest()}
        path=out/(label+'.json');path.write_text(json.dumps(value,sort_keys=True,indent=2)+'\n');artifacts[label]=path
    policy=build_policy(artifacts['models'],artifacts['features'],artifacts['risk'],artifacts['strategy'],artifacts['protocol'],out/'exposure_index.json',source_commit=commit,now=datetime.now(timezone.utc))
    (out/'policy.json').write_text(json.dumps(policy,indent=2)+'\n')
    capture={'version':'s5.forward.capture.v1','records':[],'source_role':'ACTUAL_CME_MNQ_CONTRACT','frozen_policy_sha256':canonical_hash(policy),'execution_permitted':False}
    result=evaluate_forward_capture(policy,capture,exposed_bar_ids=ids,evaluated_at_utc=datetime.now(timezone.utc).isoformat())
    (out/'empty_capture_screening.json').write_text(json.dumps(result,indent=2)+'\n')
    receipt={'version':'s04.forward.preparation.v1','source_commit':commit,'exposure_id_count':len(ids),
       'policy_sha256':canonical_hash(policy),'frozen_at_utc':policy['frozen_at_utc'],'actual_observations':0,
       'actual_predictions':0,'mature_labels':0,'producer_entitlement':'BLOCKED_EXTERNAL_MISSING_DEMO_MARKETDATA_KEYS',
       'external_notarization':False,'execution_permitted':False}
    (out/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n');print(json.dumps(receipt))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--package',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--source-commit',required=True);p.add_argument('--raw',type=Path,required=True);a=p.parse_args();prepare(a.package,a.out,a.source_commit,a.raw)
