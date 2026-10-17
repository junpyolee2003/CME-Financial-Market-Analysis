"""Raw headers are read in a separate process, never the SQLite writer PID."""
import argparse,json,os,struct,subprocess
from pathlib import Path


def files(path):
    result={}
    for suffix in ('','-wal','-shm','-journal'):
        p=Path(str(path)+suffix)
        try:
            s=p.stat();result[suffix or 'main']={'bytes':s.st_size,'inode':s.st_ino,'device':s.st_dev}
        except FileNotFoundError:result[suffix or 'main']=None
    return result


def header(path):
    path=Path(path);result={'files':files(path),'reader_pid':os.getpid()}
    with path.open('rb') as stream:h=stream.read(100)
    if len(h)!=100 or h[:16]!=b'SQLite format 3\0':raise ValueError('W3_INVALID_HEADER')
    size=struct.unpack('>H',h[16:18])[0];size=65536 if size==1 else size
    result.update(page_size=size,header_pages=struct.unpack('>I',h[28:32])[0],
        header_change_counter=struct.unpack('>I',h[24:28])[0],header_valid_for=struct.unpack('>I',h[92:96])[0],
        sqlite_writer_version=struct.unpack('>I',h[96:100])[0],read_version=h[19],write_version=h[18],
        physical_pages=result['files']['main']['bytes']//size,
        trailing_bytes=result['files']['main']['bytes']%size)
    return result


def isolated_header(path):
    import sys
    p=subprocess.run([sys.executable,'-m',__name__,'--path',str(path)],capture_output=True,text=True,timeout=15,check=True)
    return json.loads(p.stdout)


def environment(path):
    path=Path(path).resolve();s=os.statvfs(path.parent)
    result={'device':path.parent.stat().st_dev,'free_bytes':s.f_bavail*s.f_frsize,'free_inodes':s.f_favail,
        'sqlite_volume_scope':'LOCAL_MOUNT_NOT_HOST_REBOOT_DURABILITY_CERTIFIED'}
    try:
        p=subprocess.run(['findmnt','-T',str(path.parent),'-n','-o','TARGET,FSTYPE,MAJ:MIN'],capture_output=True,text=True,check=True)
        result['mount']=p.stdout.strip()
    except (OSError,subprocess.SubprocessError):result['mount']=None
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--path',required=True);a=p.parse_args();print(json.dumps(header(a.path)))
