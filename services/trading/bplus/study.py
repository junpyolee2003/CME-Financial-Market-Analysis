"""Causal study contracts reuse existing walk-forward research; no self-approval."""
from .validation import gates,content_hash
from ..research import walk_forward_splits,research_candidates


def research_plan(bar_count,*,dataset_hash,parameters,embargo_bars=3):
    if embargo_bars<3:raise ValueError('15_MINUTE_EMBARGO_REQUIRED')
    folds,holdout=walk_forward_splits(bar_count,purge=3)
    records=[]
    for train_end,start,end in folds:
        evaluation_start=start+embargo_bars
        if train_end+3>start or evaluation_start>=end:raise ValueError('PURGE_EMBARGO_OVERLAP')
        records.append({'train_end_exclusive':train_end,'validation_start':evaluation_start,'validation_end_exclusive':end,
                        'purge_bars':3,'embargo_bars':embargo_bars})
    plan={'dataset_hash':dataset_hash,'parameters':parameters,'folds':records,'holdout_start':holdout,
          'holdout_end_exclusive':bar_count,'scope':'PREREGISTRATION_REQUIRED_BEFORE_FINAL_HOLDOUT',
          'ablations':['BASELINE','FIXED_SIZE','ATR_SIZE','REGIME_CONTEXT','BPLUS_FULL']}
    return {**plan,'plan_hash':content_hash(plan),'execution_permitted':False}


def qualify_existing_research(report,stage1_manifest):
    # Existing v1 report is useful research evidence, not enough to pass B+ G2-G5.
    count=sum(c.get('validation_trade_count',0) for c in report.get('candidates',[]))
    result=gates({'stage1_approved':stage1_manifest.get('approved_for_unqualified_research') is True,
                  'actual_contract_data':report.get('data_audit',{}).get('actual_mnq') is True,
                  'oos_trades':count,'multiple_testing_adjusted':False,'preregistered_before_holdout':False})
    return {**result,'v1_report_hash':content_hash(report),'auto_release_promotion':False,
            'ablation_comparison_status':'BLOCKED_STAGE1_AND_PREREGISTERED_COMMON_HOLDOUT_REQUIRED',
            'real_data_profitability_validated':False}
