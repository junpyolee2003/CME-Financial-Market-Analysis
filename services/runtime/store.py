"""Atomic JSON state store for disposable operational provider data."""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

ROOT=Path(__file__).resolve().parents[2]
DEFAULT_ROOT=ROOT/"data/runtime/providers"


class RuntimeStateStore:
    def __init__(self, root: Path | None=None):
        self.root=(root or Path(os.getenv('DASHBOARD_PROVIDER_STATE_DIR',str(DEFAULT_ROOT)))).resolve()
        self.root.mkdir(parents=True,exist_ok=True)

    def path(self, provider: str, dataset_id: str) -> Path:
        safe_provider="".join(c for c in provider.lower() if c.isalnum() or c in "_-")
        safe_dataset="".join(c for c in dataset_id.upper() if c.isalnum() or c in "_-")
        return self.root/safe_provider/f"{safe_dataset}.json"

    def write(self, provider: str, dataset_id: str, payload: dict[str,Any]) -> Path:
        target=self.path(provider,dataset_id)
        target.parent.mkdir(parents=True,exist_ok=True)
        encoded=(json.dumps(payload,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+"\n").encode()
        fd,name=tempfile.mkstemp(prefix=f".{target.stem}.",suffix=".tmp",dir=target.parent)
        try:
            with os.fdopen(fd,"wb") as handle:
                handle.write(encoded); handle.flush(); os.fsync(handle.fileno())
            os.replace(name,target)
        finally:
            if os.path.exists(name): os.unlink(name)
        return target

    def read(self, provider: str, dataset_id: str) -> dict[str,Any] | None:
        path=self.path(provider,dataset_id)
        try:
            result = json.loads(path.read_text(encoding="utf-8"), parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
            return result if isinstance(result, dict) else None
        except (OSError, ValueError, UnicodeError):
            return None

    def list_provider(self, provider: str) -> list[dict[str,Any]]:
        directory=self.path(provider,"x").parent
        return [row for path in sorted(directory.glob("*.json")) if (row := self.read(provider, path.stem)) is not None] if directory.exists() else []

