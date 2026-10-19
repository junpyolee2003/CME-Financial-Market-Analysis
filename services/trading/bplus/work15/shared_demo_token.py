"""Existing receiver issues; SDK consumers never create another OAuth issuer."""
from pathlib import Path
import json, os, tempfile, time, stat

def token_path(root):
    """One explicit absolute path for the existing producer and SDK consumer."""
    value=os.environ.get('WORK15_SHARED_DEMO_TOKEN_FILE')
    path=Path(value) if value else Path(root)/'data/runtime/competition2026/work15_demo_token.json'
    if not path.is_absolute():raise ValueError('ABSOLUTE_SHARED_TOKEN_PATH_REQUIRED')
    return path

def publish(path,token,expires):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    if path.is_symlink():raise ValueError('TOKEN_SYMLINK_REFUSED')
    fd,tmp=tempfile.mkstemp(dir=path.parent,prefix='.work15_token_')
    try:
        os.fchmod(fd,0o600)
        with os.fdopen(fd,'w') as f:
            json.dump({'access_token':token,'expires_at':expires,'paper_trading':True},f)
            f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def consume(path):
    try:fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    except FileNotFoundError as exc:
        raise ValueError('SHARED_DEMO_TOKEN_FILE_MISSING') from exc
    try:
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_mode&0o077 or info.st_size>16384:
            raise ValueError('PRIVATE_DEMO_TOKEN_FILE_REQUIRED')
        f=os.fdopen(fd,'r');fd=None
        with f:data=json.load(f)
    finally:
        if fd is not None:os.close(fd)
    if data.get('paper_trading') is not True or not isinstance(data.get('access_token'),str):
        raise ValueError('DEMO_TOKEN_SCOPE_REQUIRED')
    expires=data.get('expires_at')
    if type(expires) not in (float,int) or not time.time()+300<expires<time.time()+172800:
        raise ValueError('SHARED_DEMO_TOKEN_EXPIRED')
    return data['access_token'],expires
