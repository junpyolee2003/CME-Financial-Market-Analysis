"""Standalone loopback, bearer-authenticated, read-only Work15 research report.

No model loading, broker credentials, collector loop, trades or mutations.
Reuses the existing constant-time authentication and 256 KiB read-only handler.
"""
from __future__ import annotations
import argparse
from http.server import ThreadingHTTPServer
from pathlib import Path
from scripts.work15_research_shadow import make_report_handler

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--report",type=Path,default=Path("data/runtime/competition2026/work15_research_shadow.json"))
    p.add_argument("--token-file",type=Path,required=True)
    args=p.parse_args()
    token_file=args.token_file.resolve()
    if not token_file.is_file() or token_file.stat().st_mode & 0o077:
        raise SystemExit("BLOCKED_INSECURE_OR_MISSING_TOKEN_FILE")
    token=token_file.read_text(encoding="utf-8").strip()
    if len(token)<48 or any(c.isspace() for c in token):
        raise SystemExit("BLOCKED_INVALID_TOKEN")
    if not args.report.is_file():
        raise SystemExit("BLOCKED_MISSING_RESEARCH_REPORT")
    with ThreadingHTTPServer(("127.0.0.1",8771),make_report_handler(args.report,token)) as server:
        print("WORK15_READONLY_API_LOOPBACK_READY:8771",flush=True)
        server.serve_forever()
if __name__=="__main__":
    main()
