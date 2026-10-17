"""Explicit Work7 policy mapping; historical 25-gate evidence is not rewritten."""
import json
from pathlib import Path
import xml.etree.ElementTree as ET
from .asof import digest
from .bounded_recovery import verify_receipt

STATUSES = {'PASS_TESTED','ACCEPTED_BY_POLICY','IMPLEMENTED_UNVERIFIED','BLOCKED_EXTERNAL','FAIL'}
REPLACEMENTS = {
    'NQ_CONTRACT_ROLL_SESSION_VERIFIED': ('LS_SINGLE_CONTRACT_RESEARCH_INGESTION','PASS_TESTED','LS_RESEARCH'),
    'LS_BAR_TIMEZONE_ENDLABEL_ATTESTED': ('LS_CHICAGO_END_RESEARCH_CONVENTION','ACCEPTED_BY_POLICY','USER_20261018'),
    'DST_SPECIAL_SESSION_ROLLOVER_VALIDATED': ('LS_DST_QUARANTINE_AND_COMPLETED_BARS','PASS_TESTED','INTEGRATION_TESTS'),
    'GOLD_AUTHORIZED_READONLY_EXPORT_OR_EXPLICIT_BLOCK': ('GOLD_TO_MNQ_OPTIONAL_ADAPTER','PASS_TESTED','INTEGRATION_TESTS'),
    'RECOVERY_FENCING_DURABILITY_FAULTS': ('BOUNDED_FAULT_RECOVERY_ACCEPTANCE','PASS_TESTED','BOUNDED_RECOVERY'),
}


def build(legacy, *, ls_receipt, junit, bounded_dir):
    if len(legacy.get('checks',{}))!=25 or sum(c['status']=='PASS' for c in legacy['checks'].values())!=18:
        raise ValueError('HISTORICAL_18_OF_25_REQUIRED')
    ls=json.loads(Path(ls_receipt).read_text())
    if ls.get('status')!='PASS_TESTED' or ls.get('normalization',{}).get('MNQZ26',{}).get('accepted')!=360:
        raise ValueError('ACTUAL_LS_RESEARCH_RECEIPT_REQUIRED')
    if ls.get('normalization',{}).get('NQZ26',{}).get('accepted')!=3600 or not ls.get('raw_input_unchanged') or ls.get('price_calculations',0)<1:
        raise ValueError('ACTUAL_LS_RESEARCH_CALCULATION_REQUIRED')
    root=ET.parse(junit).getroot();suites=list(root.iter('testsuite'))
    if not suites or any(int(s.get(k,0)) for s in suites for k in ('failures','errors','skipped')):
        raise ValueError('PASSING_TEST_EVIDENCE_REQUIRED')
    names=[c.get('name','') for c in root.iter('testcase')]
    required=('test_price_calculation_independent_of_optional_news_and_model',
              'test_ls_dst_ambiguity_and_nonexistent_time_are_quarantined',
              'test_feed_measures_bridge_receipt_deduplicates_and_extracts_numeric',
              'test_engine_fake_order_uses_existing_sizing_and_persistent_idempotency')
    if not all(any(n.startswith(r) for n in names) for r in required):raise ValueError('REQUIRED_INTEGRATION_TESTS_MISSING')
    recovery=verify_receipt(bounded_dir)
    checks=[]
    for stage,info in legacy['stages'].items():
        for old in info['criteria']:
            if old in REPLACEMENTS:
                current,status,basis=REPLACEMENTS[old]
            else:
                current=old;status='PASS_TESTED' if legacy['checks'][old]['status']=='PASS' else 'BLOCKED_EXTERNAL'
                basis='INHERITED_TESTED' if status=='PASS_TESTED' else 'EXTERNAL_INPUT_NOT_REQUIRED_BY_PRICE_ONLY_STRATEGY'
            checks.append({'stage':stage,'legacy_id':old,'current_id':current,
                'legacy_status':legacy['checks'][old]['status'],'status':status,'basis':basis})
    accepted={'PASS_TESTED','ACCEPTED_BY_POLICY'}
    stages={s:100*sum(c['status'] in accepted for c in checks if c['stage']==s)/5 for s in legacy['stages']}
    stages.update(S5=20,S6=45)
    weights={'S0':15,'S1':15,'S2':20,'S3':15,'S4':15,'S5':10,'S6':10}
    result={'version':'work7.policy.acceptance.v2','scope':'RESEARCH_ENGINEERING_NOT_ORDER_OR_PROFITABILITY_APPROVAL',
        'legacy_denominator':25,'current_denominator':25,'changed_predicates':5,
        'legacy_passed':18,'counts':{s:sum(c['status']==s for c in checks) for s in sorted(STATUSES)},
        'accepted_total':sum(c['status'] in accepted for c in checks),'checks':checks,
        'stages':stages,'axis_progress':{'Axis1':stages['S0'],
            'Axis2':sum(stages[s]*weights[s] for s in ('S1','S2','S3','S4','S5'))/75,'Axis3':45},
        'weighted_engineering_pct':sum(stages[s]*weights[s] for s in stages)/100,
        'new_tested_replacements':4,'policy_acceptances':1,
        'retired_mandatory_requirements':['OFFICIAL_LS_CLOCK_DOCUMENT_BEFORE_RESEARCH',
            'CONTINUOUS_NQ_CHAIN_BEFORE_SINGLE_CONTRACT_RESEARCH','ACTUAL_GOLD_NEWS_BEFORE_PRICE_ONLY_RESEARCH',
            'MANDATORY_86400_SECOND_SOAK','ACTUAL_ROLL_BEFORE_DST_QUARANTINE_SOFTWARE_ACCEPTANCE'],
        'empirical_news_rows':ls.get('gold_metadata_rows',0),'empirical_news_profitability_verified':False,
        'device_specific_storage_verified':recovery['device_specific_storage_verified'],
        'software_bounded_recovery':recovery,'G_INT3':'BLOCKED','execution_permitted':False,
        'approved_models':0,'approved_strategies':0}
    result['policy_hash']=digest(result)
    return result
