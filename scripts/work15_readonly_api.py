"""Standalone loopback, bearer-authenticated, read-only Work15 research report.

No model loading, broker credentials, collector loop, trades or mutations.
Reuses the existing constant-time authentication and 256 KiB read-only handler.
"""
from __future__ import annotations
import argparse
from http.server import ThreadingHTTPServer
from pathlib import Path
import hmac
from http.server import BaseHTTPRequestHandler

def make_report_handler(report_path,token):
    """Self-contained GET-only endpoint, no imports from model or broker code."""
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,format,*args):
            return
        def do_GET(self):
            if self.path!="/v1/research/summary":
                self.send_error(404)
                return
            expected=("Bearer "+token).encode()
            provided=self.headers.get("Authorization","").encode()
            if not hmac.compare_digest(provided,expected):
                self.send_response(401)
                self.send_header("Cache-Control","no-store")
                self.end_headers()
                return
            try:
                body=Path(report_path).read_bytes()
                if len(body)>262144:raise ValueError("OVERSIZED_REPORT")
            except (OSError,ValueError):
                self.send_response(503)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type","application/json; charset=utf-8")
            self.send_header("Cache-Control","no-store")
            self.send_header("Content-Length",str(len(body)))
            self.end_headers()
            self.wfile.write(body)
    return Handler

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
