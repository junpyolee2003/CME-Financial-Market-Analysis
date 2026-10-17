"""Bounded offline W3 WAL soak; Work overlay is explicitly only a control.

No automatic repair/retry or trading. A target preflight failure creates no DB.
The 24h flag is based on monotonic measured time, never requested duration.
"""
import json,os,platform,subprocess,time
from datetime import datetime,timezone
from pathlib import Path
from ..w3.storage import AuditedSQLite
from ..w2.storage import SafeSQLite
from ..w3.audit_verify import verify
from .asof import digest


def target_inventory(root):
    root=Path(root).resolve()
    if not root.is_dir():raise ValueError('EXISTING_TARGET_DIRECTORY_REQUIRED')
    usage=os.statvfs(root)
    def mount(path):
        p=subprocess.run(['findmnt','-T',str(path),'-n','-J','-o','TARGET,FSTYPE,SOURCE,MAJ:MIN'],capture_output=True,text=True,timeout=10,check=True)
        return json.loads(p.stdout)['filesystems'][0]
    target=mount(root);work=mount(Path.cwd());kernel=platform.release()
    trusted= 'microsoft' in kernel.lower() and target['fstype']=='ext4' and not str(root).startswith('/mnt/')
    # Target must be an actual WSL ext4 mount. Its durable-host/reboot behavior
    # is still not certified by a process-level soak or by this classification.
    return {'kernel':kernel,'target':target,'work':work,'device':root.stat().st_dev,
      'same_mount_as_work':target==work,'free_bytes':usage.f_bavail*usage.f_frsize,
      'free_inodes':usage.f_favail,'wsl_ext4_target_available':trusted,
      'host_reboot_durability_verified':False,'execution_permitted':False}


def soak(root,*,seconds=86400,interval=60,control=False):
    root=Path(root);inventory=target_inventory(root)
    if not 1<=seconds<=172800 or not .05<=interval<=300:raise ValueError('BOUNDED_SOAK_DURATION_REQUIRED')
    if not control and not inventory['wsl_ext4_target_available']:
        return {'status':'BLOCKED_WINDOWS_WSL_EXT4_TARGET_NOT_ACCESSIBLE','inventory':inventory,
          'actual_elapsed_seconds':0,'transactions':0,'long_soak_24h_pass':False,
          'G_INT3':'BLOCKED','execution_permitted':False}
    out=root/('work2_soak_'+str(time.time_ns()));out.mkdir(mode=0o700)
    plan={'version':'work2.soak.plan.v1','requested_seconds':seconds,'interval_seconds':interval,
      'scope':'WORK_CONTROL_NOT_TARGET' if control else 'WSL_EXT4_TARGET_OFFLINE_QA',
      'inventory':inventory,'execution_permitted':False,'G_INT3':'BLOCKED'}
    (out/'plan.json').write_text(json.dumps(plan,indent=2)+'\n')
    path=out/'ledger.sqlite3';audit=out/'audit.jsonl';start=time.monotonic();count=0
    started=datetime.now(timezone.utc).isoformat();store=None;checks=[]
    def receipt(status,error=None):
        elapsed=time.monotonic()-start
        r={'version':'work2.soak.receipt.v1','status':status,'plan_hash':digest(plan),'started_at_utc':started,
          'finished_at_utc':datetime.now(timezone.utc).isoformat(),'actual_elapsed_seconds':elapsed,
          'transactions':count,'checks':checks,'scope':plan['scope'],'error_type':error,
          'long_soak_24h_pass':status=='COMPLETED' and not control and elapsed>=86400,
          'G_INT3':'BLOCKED','execution_permitted':False,'account_requests':0,'external_orders':0}
        r['receipt_hash']=digest(r);return r
    try:
        store=AuditedSQLite(path,audit_path=audit,create=True)
        with store.transaction() as db:
            db.execute('CREATE TABLE soak(n INTEGER PRIMARY KEY,value TEXT NOT NULL)')
            db.execute('CREATE TABLE invariant(e0 REAL NOT NULL,execution INTEGER CHECK(execution=0),unknown_order TEXT)')
            db.execute("INSERT INTO invariant VALUES(100000,0,'UNKNOWN_REQUIRES_REVIEW')")
        while time.monotonic()-start<seconds:
            if (out/'STOP').exists():break
            with store.transaction() as db:db.execute('INSERT INTO soak VALUES(?,?)',(count,digest(count)))
            count+=1
            check=store.checkpoint()
            checks.append({'transaction':count,'elapsed_seconds':time.monotonic()-start,
              'integrity':check['integrity'],'consistent':check['consistent']})
            # Append bounded per-interval evidence before waiting. Never claim
            # the requested horizon if the process is interrupted.
            with (out/'progress.jsonl').open('a') as f:
                f.write(json.dumps(checks[-1])+'\n');f.flush();os.fsync(f.fileno())
            time.sleep(min(interval,max(0,seconds-(time.monotonic()-start))))
        with store.transaction() as db:
            assert db.execute('SELECT COUNT(*) FROM soak').fetchone()[0]==count
            assert db.execute('SELECT * FROM invariant').fetchone()==(100000.,0,'UNKNOWN_REQUIRES_REVIEW')
        snapshot=out/'snapshot.sqlite3';store.backup_snapshot(snapshot)
        # Explicitly authorized isolated QA restore to NEW path only, no live
        # ledger replacement, no risk state reset and no user account involved.
        restored=SafeSQLite.restore_snapshot(snapshot,out/'restored.sqlite3',review_approved=True)
        with restored.transaction() as db:
            assert db.execute('SELECT COUNT(*) FROM soak').fetchone()[0]==count
            assert db.execute('SELECT * FROM invariant').fetchone()==(100000.,0,'UNKNOWN_REQUIRES_REVIEW')
        store.close();store=None
        chain=verify(audit)
        assert not chain['unclosed_transactions']
        r=receipt('STOPPED' if (out/'STOP').exists() else 'COMPLETED');r['audit_chain']=chain
        r.pop('receipt_hash');r['receipt_hash']=digest(r)
    except BaseException as e:
        r=receipt('FAILED_CLOSED',type(e).__name__)
        (out/'failure.json').write_text(json.dumps(r,indent=2)+'\n')
        raise
    finally:
        if store is not None:store.close()
    (out/'receipt.json').write_text(json.dumps(r,indent=2)+'\n')
    return r
