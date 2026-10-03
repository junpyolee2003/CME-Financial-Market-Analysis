"""Portable local user-state backup; isolated from all research/model inputs."""
from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ROOT = ROOT / "data/runtime/user-data"
ALLOWED = {"preferences", "portfolio", "journal", "alerts", "reports"}
FORBIDDEN = re.compile(r"api[_-]?key|secret|password|access[_-]?token|refresh[_-]?token", re.I)


class UserDataStore:
    def __init__(self, root: Path | None = None):
        self.root = (root or Path(os.getenv("DASHBOARD_USER_DATA_DIR", str(DEFAULT_ROOT)))).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, section: str) -> Path:
        if section not in ALLOWED:
            raise ValueError("UNSUPPORTED_USER_STATE_SECTION")
        return self.root / f"{section}.json"

    def read(self, section: str) -> dict | None:
        path = self._path(section)
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def write(self, section: str, payload: dict) -> Path:
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2)
        if FORBIDDEN.search(encoded):
            raise ValueError("SECRET_LIKE_FIELD_REJECTED")
        target = self._path(section)
        fd, name = tempfile.mkstemp(prefix=f".{section}.", suffix=".tmp", dir=self.root)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(encoded + "\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(name, target)
        finally:
            if os.path.exists(name):
                os.unlink(name)
        return target

    def delete(self, section: str) -> bool:
        path = self._path(section)
        if not path.exists():
            return False
        path.unlink()
        return True
