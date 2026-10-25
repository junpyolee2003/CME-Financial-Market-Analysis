"""Durable, non-trading last-valid four-family direction checkpoint."""
import json
import os
import tempfile
from pathlib import Path

def load(path, *, model_hash, contract):
    path=Path(path)
    try:
        if path.is_symlink() or not path.is_file():
            return None
        saved=json.loads(path.read_text(encoding='utf-8'))
        if (saved.get('model_hash')!=model_hash or
            saved.get('contract')!=contract or
            saved.get('model_direction') not in ('LONG','SHORT') or
            not saved.get('model_time') or not saved.get('computed_at')):
            return None
        return saved
    except (OSError,ValueError,TypeError):
        return None

def save(path,payload):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    name=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',
                dir=path.parent,prefix='.direction-',delete=False) as tmp:
            name=tmp.name
            os.fchmod(tmp.fileno(),0o600)
            json.dump(payload,tmp,allow_nan=False,sort_keys=True)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(name,path)
    finally:
        if name and os.path.exists(name):
            os.unlink(name)
