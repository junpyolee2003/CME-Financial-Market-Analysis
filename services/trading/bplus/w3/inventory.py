"""Read-only storage availability inventory; never provisions or probes accounts."""
import argparse,json,shutil,sqlite3
from pathlib import Path
from contextlib import closing
from .probe import environment


def inspect(workspace):
    paths=[Path(workspace).resolve(),Path('/tmp'),Path('/dev/shm')]
    volumes={str(p):environment(p/'unused-observation-name') for p in paths if p.is_dir()}
    with closing(sqlite3.connect(':memory:')) as db:
        sqlite={'version':sqlite3.sqlite_version,'source_id':db.execute('SELECT sqlite_source_id()').fetchone()[0],
            'compile_options':[r[0] for r in db.execute('PRAGMA compile_options')]}
    binaries={n:shutil.which(n) for n in ('postgres','initdb','pg_ctl','psql','docker','podman')}
    maps=[]
    try:
        maps=sorted({line.split()[-1] for line in Path('/proc/self/maps').read_text().splitlines() if 'sqlite' in line.lower() and '/' in line})
    except OSError:pass
    return {'version':'w3.storage.inventory.v1','paths':volumes,'sqlite':sqlite,'sqlite_named_loaded_modules':maps,
        'postgres_container_executables':binaries,'distinct_durable_volume':'BLOCKED_NO_SEPARATE_VOLUME_PROVIDED',
        'postgres_comparison':'BLOCKED_NO_LOCAL_POSTGRES_OR_CONTAINER' if not any(binaries.values()) else 'REVIEW_REQUIRED_NOT_EXECUTED',
        'workspace_and_tmp_are_distinct':volumes[str(paths[0])]['device']!=volumes['/tmp']['device'],
        'tmpfs_is_durability_evidence':False,'cloud_resources_created':0,'account_or_service_probes':0,
        'execution_permitted':False,'limits':['Mount/device inventory does not attest host reboot or hardware fsync durability.',
            'No unmounted block device was formatted, mounted or assumed authorized.']}


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--workspace',default='.');p.add_argument('--out',required=True);a=p.parse_args()
    r=inspect(a.workspace);Path(a.out).write_text(json.dumps(r,indent=2)+'\n');print(json.dumps({k:v for k,v in r.items() if k not in ('paths','sqlite')},indent=2))
