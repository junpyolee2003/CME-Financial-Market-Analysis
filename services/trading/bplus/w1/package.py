"""Verify inert R1 artifacts before atomic isolated extraction; never deserialize code.

Hashes establish byte identity with the supplied package, not market/PIT approval.
"""
import gzip
import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

R1_SHA256 = "950474baa0a22c2820aa1afb1daf0240f789e4d45bda90ea5f745a2627e828e1"
R1_FILES = 227
VERSION = "w1.r1.package.v1"
_CREDENTIAL_FIELDS = {"api_key", "apikey", "api_secret", "secret_key", "access_token", "refresh_token", "client_secret", "password", "private_key", "telegram_session", "session_string", "authorization", "appsecret", "app_secret"}
_PRIVATE = re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH |ENCRYPTED )?PRIVATE KEY-----|(?:AKIA|ASIA)[A-Z0-9]{16}")
_ALLOWED = {".json", ".gz", ".txt", ".md", ".sqlite3"}


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""): digest.update(block)
    return digest.hexdigest()


def _safe_name(name):
    path = PurePosixPath(name)
    if not name or "\\" in name or name.startswith("/") or any(x in (".", "..") for x in name.split("/")) or ":" in name or path.as_posix() != name:
        raise ValueError("R1_UNSAFE_ARCHIVE_PATH")
    if path.suffix not in _ALLOWED or any(x.lower() in {".env", "credentials", "secrets", "sessions"} for x in path.parts):
        raise ValueError("R1_UNEXPECTED_OR_SENSITIVE_FILE_TYPE")
    return path


def _credentials(value):
    if isinstance(value, dict):
        for key, item in value.items():
            normalized = str(key).lower().replace("-", "_")
            if normalized in _CREDENTIAL_FIELDS and item not in (None, "", False):
                raise ValueError("R1_CREDENTIAL_FIELD_PRESENT")
            _credentials(item)
    elif isinstance(value, list):
        for item in value: _credentials(item)
    elif isinstance(value, str) and _PRIVATE.search(value.encode()):
        raise ValueError("R1_PRIVATE_KEY_MATERIAL_PRESENT")


def _scan(name, body):
    if _PRIVATE.search(body): raise ValueError("R1_PRIVATE_KEY_MATERIAL_PRESENT")
    if name.endswith(".json"):
        _credentials(json.loads(body))
    elif name.endswith(".sqlite3"):
        import sqlite3
        db=sqlite3.connect(":memory:")
        try:
            db.deserialize(body)
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA query_only=ON")
            allowed={"freeze","freeze_detail","predictions","outcomes","snapshots","horizon_outcomes"}
            tables=[x[0] for x in db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
            if not set(tables)<=allowed:raise ValueError("R1_UNEXPECTED_SQLITE_TABLE")
            for table in tables:
                for row in db.execute('SELECT * FROM "'+table+'"'):
                    for item in row:
                        if isinstance(item,str):
                            if _PRIVATE.search(item.encode()):raise ValueError("R1_PRIVATE_KEY_MATERIAL_PRESENT")
                            if item.lstrip().startswith(("{","[")):_credentials(json.loads(item))
        finally:db.close()
    elif name.endswith(".gz"):
        # Streaming avoids zip/gzip bombs. CSV values are inert, JSON rows get
        # exact credential-field inspection without executing a supplied parser.
        import io
        total = 0
        with gzip.GzipFile(fileobj=io.BytesIO(body)) as f:
            for line in f:
                total += len(line)
                if total > 1024 * 1024 * 1024 or len(line) > 16 * 1024 * 1024:
                    raise ValueError("R1_EXPANSION_LIMIT")
                if _PRIVATE.search(line): raise ValueError("R1_PRIVATE_KEY_MATERIAL_PRESENT")
                if name.endswith(".jsonl.gz") and line.strip(): _credentials(json.loads(line))


def load_r1_package(path, out, *, expected_sha256=R1_SHA256, expected_files=R1_FILES):
    """Return byte-identity receipt, extracting only into a NEW output directory.

    Tests can supply explicitly different expected hashes/counts for tiny QA
    archives. Their receipt carries is_canonical_r1=False and SYNTHETIC_QA role.
    No .py/pickle/joblib/native library execution or model deserialization occurs.
    """
    path, out = Path(path), Path(out)
    if out.exists(): raise ValueError("R1_NEW_ISOLATED_OUTPUT_REQUIRED")
    digest = sha256_file(path)
    if digest != expected_sha256: raise ValueError("R1_ZIP_SHA256_MISMATCH")
    bodies = {}
    with zipfile.ZipFile(path) as z:
        infos = z.infolist()
        if len(infos) != expected_files: raise ValueError("R1_FILE_COUNT_MISMATCH")
        if len({i.filename for i in infos}) != len(infos): raise ValueError("R1_DUPLICATE_ARCHIVE_PATH")
        if sum(i.file_size for i in infos) > 256 * 1024 * 1024: raise ValueError("R1_ARCHIVE_SIZE_LIMIT")
        for info in infos:
            _safe_name(info.filename)
            mode = info.external_attr >> 16
            if info.is_dir() or stat.S_ISLNK(mode) or (stat.S_IFMT(mode) not in (0, stat.S_IFREG)) or info.flag_bits & 1:
                raise ValueError("R1_LINK_DIRECTORY_OR_ENCRYPTION_FORBIDDEN")
            if info.file_size > 64 * 1024 * 1024: raise ValueError("R1_ENTRY_SIZE_LIMIT")
            bodies[info.filename] = z.read(info)
        if "package_manifest.json" not in bodies: raise ValueError("R1_MANIFEST_REQUIRED")
        manifest = json.loads(bodies["package_manifest.json"])
        if manifest.get("version") != "r1.package.entries.v1": raise ValueError("R1_MANIFEST_VERSION")
        entries = manifest.get("entries", [])
        if len({x["path"] for x in entries}) != len(entries) or {x["path"] for x in entries} != set(bodies) - {"package_manifest.json"}:
            raise ValueError("R1_MANIFEST_ENTRY_SET_MISMATCH")
        for entry in entries:
            body = bodies[entry["path"]]
            if len(body) != entry["bytes"] or hashlib.sha256(body).hexdigest() != entry["sha256"]:
                raise ValueError("R1_ENTRY_HASH_MISMATCH")
        for name, body in bodies.items(): _scan(name, body)
    out.parent.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix=".r1-verify-", dir=out.parent))
    try:
        for name, body in bodies.items():
            dest = temp.joinpath(*PurePosixPath(name).parts)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(body)
        # Avoid silently replacing a concurrently-created destination.
        if out.exists(): raise ValueError("R1_OUTPUT_RACE")
        os.rename(temp, out)
    except Exception:
        shutil.rmtree(temp, ignore_errors=True)
        raise
    canonical = digest == R1_SHA256 and expected_files == R1_FILES
    return {"version": VERSION, "zip_sha256": digest, "zip_bytes": path.stat().st_size,
            "files": len(bodies), "verified_manifest_entries": len(entries),
            "is_canonical_r1": canonical, "role": "RETROSPECTIVE" if canonical else "SYNTHETIC_QA",
            "source_code_executed": False, "native_models_deserialized": False,
            "credentials_detected": False, "credential_scan_method":"EXACT_JSON_FIELDS_PRIVATE_KEY_PATTERNS_READONLY_SQLITE_NO_CERTIFICATION",
            "forward_live_received_rows": 0,
            "verified_nq_rows": 0, "actual_news_records": 0,
            "pit_approved": False, "execution_permitted": False}
