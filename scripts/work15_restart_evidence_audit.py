"""Read-only local evidence for a guarded Work15 repair.

Does not start LS SDK, create a journal owner, change SQLite PRAGMAs,
alter release locks, restart a unit or transmit orders.
Local journal state is never sufficient proof of broker flat.
"""
from pathlib import Path
import json
import sqlite3
import subprocess

ROOT=Path(__file__).resolve().parents[1]
DB=ROOT/'data/runtime/competition2026/work15_broker_command.sqlite'

def service(name):
    p=subprocess.run(['systemctl','show',name,'--property=MainPID,ActiveState','--no-pager'],
                     capture_output=True,text=True,timeout=5)
    data=dict(line.split('=',1) for line in p.stdout.splitlines() if '=' in line)
    return {'active':data.get('ActiveState'),'pid_present':data.get('MainPID','0') not in ('0','')}

def sql(conn,statement):
    return conn.execute(statement).fetchall()

def main():
    print('SERVICE',json.dumps({u:service(u) for u in ('work15-ai','work15-shadow-receiver')},sort_keys=True))
    if not DB.exists() or DB.is_symlink():
        print('JOURNAL','MISSING_OR_SYMLINK')
        print('RESTART_DECISION','BLOCKED_UNKNOWN_BROKER_EXPOSURE')
        return
    try:
        db=sqlite3.connect(DB.as_uri()+'?mode=ro',uri=True,timeout=1)
        try:
            db.execute('PRAGMA query_only=ON')
            tables={r[0] for r in sql(db,"SELECT name FROM sqlite_master WHERE type='table'")}
            if 'command' in tables:
                counts=sql(db,'SELECT state,COUNT(*) FROM command GROUP BY state')
                print('LOCAL_COMMAND_STATES',json.dumps(dict(counts),sort_keys=True))
            if 'work15_protection_consent' in tables:
                active=sql(db,'SELECT COUNT(*) FROM work15_protection_consent WHERE closed=0')[0][0]
                print('LOCAL_OPEN_PROTECTION_CONSENTS',active)
            if 'work15_protective_attempt' in tables:
                print('LOCAL_PROTECTIVE_ATTEMPTS',sql(db,'SELECT COUNT(*) FROM work15_protective_attempt')[0][0])
            if 'gate' in tables:
                gate=sql(db,"SELECT value FROM gate WHERE key='kill'")
                print('LOCAL_KILL_LATCHED',gate!=[('0',)])
        finally:db.close()
    except (sqlite3.Error,OSError) as exc:
        print('JOURNAL_READ_FAILED',type(exc).__name__)
    print('BROKER_FLAT_PROVEN',False)
    print('RESTART_DECISION','BLOCKED_UNTIL_INDEPENDENT_BROKER_FLAT_AND_NO_PENDING')
    print('NO_SDK_CONNECT; NO_SERVICE_RESTART; NO_ORDERS')

if __name__=='__main__':main()
