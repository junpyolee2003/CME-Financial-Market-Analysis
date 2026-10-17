"""Fixed-denominator completion accounting. A target is never evidence."""
ALLOWED={'PASS','BLOCKED_EXTERNAL','FAIL','NOT_RUN'}
FIELDS={'artifact_path','source_revision','input_sha256','test_command','result','source_class','status'}
WEIGHTS={'S0':15,'S1':15,'S2':20,'S3':15,'S4':15,'S5':10,'S6':10}


def assess(spec,checks,*,actual_news_rows,g_int3,execution_permitted=False):
    if execution_permitted is not False or g_int3!='BLOCKED':raise ValueError('SAFETY_LOCK_REQUIRED')
    expected={key:group['stage'] for group in spec['checks'] for key in group['required']}
    if set(checks)!=set(expected):raise ValueError('EXACT_ACCEPTANCE_DENOMINATOR_REQUIRED')
    for key,row in checks.items():
        if not FIELDS<=row.keys() or row['status'] not in ALLOWED:raise ValueError('EVIDENCE_FIELDS_REQUIRED')
        if not all(row[x] for x in FIELDS-{'status'}):raise ValueError('EMPTY_EVIDENCE_NOT_PASS')
        if actual_news_rows==0 and key in ('GOLD_AUTHORIZED_READONLY_EXPORT_OR_EXPLICIT_BLOCK','ACTUAL_NEWS_MNQ_REACTION_OR_EXPLICIT_BLOCK') and row['status']=='PASS':raise ValueError('ZERO_ACTUAL_NEWS_NOT_COMPLETE')
    stages={}
    for stage in sorted(set(expected.values())):
        keys=[k for k,s in expected.items() if s==stage];passed=sum(checks[k]['status']=='PASS' for k in keys)
        stages[stage]={'passed':passed,'required':len(keys),'verified_pct':100*passed/len(keys),
                       'status':'PASS' if passed==len(keys) else 'CONDITIONAL','criteria':keys}
    return {'version':'s04.acceptance.results.v1','stages':stages,'checks':checks,
      's0_s4_checklist_pct':100*sum(v['passed'] for v in stages.values())/len(expected),
      's0_s4_weighted_pct':sum(stages[s]['verified_pct']*WEIGHTS[s] for s in stages)/sum(WEIGHTS[s] for s in stages),
      'actual_news_rows':actual_news_rows,'G_INT3':g_int3,'approved_models':0,'approved_strategies':0,'execution_permitted':False}
