"""Read-only forensic comparison; original bytes remain immutable evidence."""
import ast
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import shutil
import sqlite3
import struct
import subprocess
from .storage import sha256


def _query(path,sql):
    # immutable is safe ONLY for the quarantined/archive copies with no writers
    # and no live WAL; never use this reader to bypass a live WAL.
    db=sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro&immutable=1',uri=True)
    try:
        rows=db.execute(sql).fetchall()
        return {'ok':True,'rows':rows}
    except sqlite3.DatabaseError as exc:
        return {'ok':False,'error':str(exc),'sqlite_errorname':getattr(exc,'sqlite_errorname',None)}
    finally:db.close()


def inspect_database(path):
    path=Path(path);before=sha256(path);size=path.stat().st_size
    with path.open('rb') as f:header=f.read(100)
    valid=header[:16]==b'SQLite format 3\x00'
    page_size=struct.unpack('>H',header[16:18])[0] if valid else None
    if page_size==1:page_size=65536
    fields={}
    if valid:
        for key,offset in [('change_counter',24),('header_page_count',28),('first_freelist_trunk',32),('freelist_count',36),('schema_cookie',40),('version_valid_for',92),('sqlite_version_number',96)]:fields[key]=struct.unpack('>I',header[offset:offset+4])[0]
        fields.update(write_version=header[18],read_version=header[19])
    roots=_query(path,"SELECT name,type,rootpage,sql FROM sqlite_master ORDER BY name")
    # Parse ONLY reachable btree roots/children, not arbitrary overflow payloads
    # which can coincidentally start with a btree type byte.
    refs=[];seen=set();pending=[r[2] for r in roots.get('rows',[]) if r[2]>0]
    pages=size//page_size if page_size else 0
    if page_size:
        with path.open('rb') as f:
            while pending:
                number=pending.pop()
                if number in seen:continue
                seen.add(number)
                if not 1<=number<=pages:refs.append({'referenced_page':number,'outside_file':True});continue
                f.seek((number-1)*page_size);data=f.read(page_size);offset=100 if number==1 else 0
                kind=data[offset] if len(data)>offset else None
                if kind not in (2,5,10,13):continue
                cells=struct.unpack('>H',data[offset+3:offset+5])[0]
                if kind in (2,5):
                    pointers=[struct.unpack('>I',data[offset+8:offset+12])[0]]
                    for i in range(min(cells,(page_size-offset-12)//2)):
                        at=offset+12+2*i;cell=struct.unpack('>H',data[at:at+2])[0]
                        if cell+4<=page_size:pointers.append(struct.unpack('>I',data[cell:cell+4])[0])
                    for child in pointers:
                        if child<1 or child>pages:refs.append({'from_btree_page':number,'referenced_page':child,'outside_file':True})
                        else:pending.append(child)
    result={'name':path.name,'sha256':before,'bytes':size,'valid_header':valid,'page_size':page_size,
        'physical_pages':pages,'trailing_bytes':size%page_size if page_size else None,'header':fields,
        'root_schema':roots,'reachable_btree_pages_examined':len(seen),'out_of_range_btree_references':refs,
        'quick_check':_query(path,'PRAGMA quick_check'),'integrity_check':_query(path,'PRAGMA integrity_check'),
        'journal_mode_on_archived_no_wal_copy':_query(path,'PRAGMA journal_mode'),
        'page_count':_query(path,'PRAGMA page_count'),'freelist_count':_query(path,'PRAGMA freelist_count'),
        'dbstat':_query(path,"SELECT name,count(*),sum(pgsize),max(pageno) FROM dbstat GROUP BY name"),
        'sidecars_present':{suffix:Path(str(path)+suffix).exists() for suffix in ('-wal','-shm','-journal')}}
    result['unchanged_after_analysis']=sha256(path)==before
    return result


def code_lifecycle_audit(repo):
    repo=Path(repo);result=[]
    for rel in ('services/trading/paper.py','services/trading/bplus/broker.py','services/trading/bplus/w1/runtime.py','services/trading/bplus/w1/replay.py','services/trading/bplus/w1/package.py'):
        text=(repo/rel).read_text();tree=ast.parse(text);calls=[]
        for node in ast.walk(tree):
            if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute) and node.func.attr in ('connect','close','commit','rollback','executescript','backup'):
                calls.append({'line':node.lineno,'call':ast.unparse(node.func)})
        result.append({'path':rel,'sha256':sha256(repo/rel),'connection_lifecycle_calls':sorted(calls,key=lambda x:x['line'])})
    return {'files':result,'findings':[
        'FakeBroker.db already uses BEGIN IMMEDIATE and explicit close/rollback; no evidence that missing close caused original corruption.',
        'sqlite3 connection context manager commits/rolls back but does not close; W1 runtime identity and package checks have short scope connections without explicit close.',
        'executescript implicitly commits; W1 uses scripts during schema initialization, not an atomic trading state transition.',
        'W2 managed connections reject executescript, use mode=rw, pin FULL/WAL, verify startup integrity, close every connection, and use SQLite backup API.',
        'Raw main-file copy of an actively WAL-writing database is not a consistent backup. Archived W1 input has no WAL sidecars; its original copying instant cannot be inferred from bytes.',
        'Original W1 failure was not observed live by this Work. Current process list or filesystem type cannot prove a historical writer/copy race.']}


def run_diagnostics(failed,normal_paths,out,repo):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    originals=[Path(failed),*(Path(p) for p in normal_paths)];hashes={str(p):sha256(p) for p in originals}
    copies=[]
    for i,path in enumerate(originals):
        copy=out/f'analysis_{i}.sqlite3'
        if not copy.exists():shutil.copyfile(path,copy)
        if sha256(copy)!=hashes[str(path)]:raise ValueError('ANALYSIS_COPY_HASH_MISMATCH')
        copies.append(inspect_database(copy))
    filesystem={}
    try:
        p=subprocess.run(['findmnt','-T',str(out),'-J','-o','TARGET,FSTYPE,OPTIONS'],capture_output=True,text=True,check=True)
        observed=json.loads(p.stdout)
        filesystem={'filesystems':[{'target':v.get('target'),'fstype':v.get('fstype'),
            'mount_flags':[flag for flag in v.get('options','').split(',') if not flag.startswith(('lowerdir=','upperdir=','workdir='))]}
            for v in observed.get('filesystems',[])]}
    except (OSError,subprocess.SubprocessError,json.JSONDecodeError) as exc:filesystem={'unavailable':type(exc).__name__}
    stat=os.statvfs(out)
    report={'schema_version':'w2.storage.forensics.v1','at_utc':datetime.now(timezone.utc).isoformat(),
        'scope':'ARCHIVED_EVIDENCE_READ_ONLY_ANALYSIS_COPIES','original_sha256':hashes,'analyses':copies,
        'originals_unchanged':all(sha256(p)==hashes[str(p)] for p in originals),
        'sqlite_runtime_version':sqlite3.sqlite_version,'compile_options':_query(copies and out/'analysis_1.sqlite3','PRAGMA compile_options'),
        'filesystem_observed_now':filesystem,'available_bytes_observed_now':stat.f_bavail*stat.f_frsize,
        'historical_capacity_or_io_error_proven':False,'code_lifecycle':code_lifecycle_audit(repo),
        'root_cause':'UNDETERMINED','causality_limits':[
            'Out-of-file btree references demonstrate malformed stored bytes, not the process or syscall that produced them.',
            'No historical WAL, rollback journal, syscall trace, disk-full event, or IO failure log was provided with failed archive.',
            'Overlay filesystem presence alone does not establish an overlayfs defect.',
            'Passing later executions and crash-recovery QA do not reproduce or explain this historical failure.'],
        'g_int3':'CONDITIONAL','automatic_repair':False,'execution_permitted':False}
    (out/'diagnostics.json').write_text(json.dumps(report,sort_keys=True,indent=2)+'\n')
    return report


def main():
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--failed',required=True)
    parser.add_argument('--normal',required=True,nargs='+')
    parser.add_argument('--out',required=True)
    parser.add_argument('--repo',default='.')
    args=parser.parse_args()
    result=run_diagnostics(args.failed,args.normal,args.out,args.repo)
    print(json.dumps({'root_cause':result['root_cause'],'originals_unchanged':result['originals_unchanged'],
        'g_int3':result['g_int3'],'execution_permitted':False},sort_keys=True))


if __name__=='__main__':main()
