"""Local-only read-only NQ/MNQ pagination or sanitized existing probe import."""
import argparse,json,sys,os,sqlite3
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from services.trading.ls_auth_probe import read_demo_credentials
from services.trading.bplus.evidence.market_history import AnalysisArchive,collect_pages,import_probe,HistoryError


def main():
    p=argparse.ArgumentParser();p.add_argument('--symbol',choices=('NQZ26','MNQZ26'),required=True)
    p.add_argument('--out',type=Path,required=True);p.add_argument('--env-file',type=Path,default=Path('.env'))
    p.add_argument('--pages',type=int,default=20);p.add_argument('--resume',action='store_true');p.add_argument('--probe-json',type=Path)
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    # Output root is a new independent analysis store, never a user raw DB.
    try:
        with AnalysisArchive(a.out/(a.symbol+'.analysis.sqlite3'),a.symbol) as archive:
            if a.probe_json:result=import_probe(a.probe_json,archive)
            else:
                key,secret=read_demo_credentials(a.env_file)
                result=collect_pages(key,secret,a.symbol,archive,max_pages=a.pages,resume=a.resume)
            export=archive.export()
            # New unique receipts avoid overwriting a previous first capture.
            from services.trading.bplus.evidence.asof import digest
            path=a.out/('sanitized_'+digest(export)+'.json')
            if not path.exists():
                with path.open('x',encoding='utf-8') as f:json.dump(export,f,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
            print(json.dumps({'status':result.get('status','LOCAL_PROBE_IMPORTED'),'rows':len(export['records']),
                 'quarantined':sum(r['quarantined'] for r in export['records']),'external_requests':result.get('external_requests',0),
                 'data_hash':export['data_hash'],'account_requests':0,'orders':0,'execution_permitted':False}))
            if result.get('status')=='LOCAL_CAPTURE_REQUIRES_EXISTING_PC_KEYS':return 2
    except (HistoryError,OSError,ValueError,sqlite3.DatabaseError) as e:
        print(json.dumps({'status':'BLOCKED_CAPTURE_REVIEW_REQUIRED','reason':str(e) if isinstance(e,HistoryError) else type(e).__name__,'execution_permitted':False}));return 1
    return 0


if __name__=='__main__':raise SystemExit(main())
