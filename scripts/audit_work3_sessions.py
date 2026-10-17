"""Audit captured official source scopes and actual transferred gaps, offline."""
import argparse,json,sys,re
from html import unescape
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from services.trading.bplus.evidence.work3_market import read_bundle,sha
from services.trading.bplus.evidence.work3_sessions import equity_roll_rows,chicago_dst_examples
from services.trading.bplus.evidence.asof import digest


def run(official,zip_path,audit):
    official=Path(official);receipts=json.loads((official/'receipts.json').read_text());by={r['id']:r for r in receipts}
    def body(key):
        raw=(official/key/'document.html').read_bytes()
        if sha(raw)!=by[key]['body_sha256']:raise ValueError('OFFICIAL_SOURCE_HASH_MISMATCH')
        return raw.decode()
    rolls=equity_roll_rows(body('CME_ROLL'))
    _,data=read_bundle(zip_path,json.loads(Path(audit).read_text()))
    translated=' '.join(unescape(re.sub('<[^>]+>',' ',body('CME_MNQ_KO'))).split())
    result={'version':'work3.official.session.scope.v1','official_receipts_sha256':sha((official/'receipts.json').read_bytes()),
      'source_sha256':{k:r.get('body_sha256') for k,r in by.items() if k.startswith('CME_') or k=='LS_O3103'},
      'customary_roll_calendar_2026':[r for r in rolls if r['year']==2026],
      'actual_contracts':['NQZ26','MNQZ26'],'observed_provider_rolls':0,'continuous_nq_verified':False,
      'actual_nq_gaps_under_chicago_end_hypothesis':data['contracts']['NQZ26']['gaps'],
      'dst_examples':chicago_dst_examples(),'provider_clock_attested':False,
      'translated_page_contains_1615_1630_eastern_halt':bool(re.search(r'4:15.{0,20}4:30',translated)),
      'rules_conflict_resolved':False,'settlement_pdf_certifies_trading_session':False,
      'brokertec_holiday_certifies_globex':False,'instrument_date_special_sessions_attested':False,
      'status':'BLOCKED_PROVIDER_CLOCK_AND_DATED_SESSION_CHAIN',
      'limitations':['Official customary roll calendar is not the observed LS continuous-chain rule.',
        'October 12 settlement PDF is not a trading-session closure notice.',
        'Translated page intraday halt requires reconciliation with current product/date rules; do not silently select a rule.',
        'Two observed 61-minute gaps match maintenance under the Chicago END hypothesis only.',
        'UTC/DST examples test zone arithmetic, not official o3103 start/end/timediff semantics.'],
      'execution_permitted':False}
    return {**result,'receipt_hash':digest(result)}


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--official',required=True);p.add_argument('--zip',required=True)
    p.add_argument('--audit',default='docs/competition2026/work3/ls_nq_mnq_sanitized_audit_2026-10-17.json');p.add_argument('--out',required=True);a=p.parse_args()
    result=run(a.official,a.zip,a.audit);path=Path(a.out)
    with path.open('x') as f:f.write(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))
