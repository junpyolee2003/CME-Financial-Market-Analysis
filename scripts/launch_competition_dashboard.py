"""Owned-process production supervisor; no research regeneration, no port-based kills."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.request import Request, urlopen
import webbrowser
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / 'data/runtime/terminal'
TITLE = 'CME 모의투자 대회용 대시보드'
CONTROL_PORT = 8769
API = 'http://127.0.0.1:8000/api/v1/health'
WEB = 'http://127.0.0.1:3000'


def load_environment():
    from dotenv import load_dotenv
    load_dotenv(ROOT / '.env', override=False)
    # The frontend embeds this URL at build time. Reject an inconsistent runtime.
    if os.getenv('PYTHON_API_HOST', '127.0.0.1') != '127.0.0.1' or os.getenv('PYTHON_API_PORT', '8000') != '8000' or os.getenv('NEXT_PUBLIC_API_BASE_URL', 'http://127.0.0.1:8000') != 'http://127.0.0.1:8000':
        raise RuntimeError('기본 로컬 주소(127.0.0.1:8000)를 사용하세요. 주소 변경은 프런트엔드 재빌드가 필요합니다.')


def request(path, token=None):
    req = Request(f'http://127.0.0.1:{CONTROL_PORT}{path}', headers={'X-Instance-Token':token or ''}, method='POST' if token else 'GET')
    with urlopen(req, timeout=2) as response: return json.load(response)


def health(url):
    try:
        with urlopen(url,timeout=2) as response:
            if url == API: return json.load(response).get('service') == 'governed-analysis-api'
            return response.status == 200
    except Exception: return False


def wait_healthy(url, children, timeout=90):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        if any(p.poll() is not None for p in children): raise RuntimeError('실행 구성요소가 종료되었습니다. data/runtime/terminal 로그를 확인하세요.')
        if health(url): return
        time.sleep(.3)
    raise RuntimeError('대시보드 준비 시간이 초과되었습니다. 로그를 확인하세요.')


def available(port):
    with socket.socket() as s:
        try: s.bind(('127.0.0.1',port)); return True
        except OSError: return False


def stop_owned(children):
    import psutil
    # Capture descendants while their owning parent is alive, never scan by name/port.
    descendants=[]
    # POSIX subprocess groups stay owned even if npm exits and reparents Next.
    if os.name != 'nt':
        import signal
        for child in children:
            if getattr(child, '_owned_process_group', False):
                try: os.killpg(child.pid, signal.SIGTERM)
                except ProcessLookupError: pass
    for child in reversed(children):
        if child.poll() is None:
            try: descendants.extend(psutil.Process(child.pid).children(recursive=True))
            except psutil.NoSuchProcess: pass
    for p in descendants:
        try: p.terminate()
        except (psutil.NoSuchProcess,psutil.AccessDenied): pass
    for p in children:
        if p.poll() is None: p.terminate()
    _,alive=psutil.wait_procs(descendants,timeout=5)
    for p in alive:
        try: p.kill()
        except (psutil.NoSuchProcess,psutil.AccessDenied): pass
    # SIGKILL is asynchronous; wait for owned descendants to release sockets.
    psutil.wait_procs(alive,timeout=5)
    for p in children:
        try: p.wait(timeout=5)
        except subprocess.TimeoutExpired: p.kill(); p.wait()


def main(argv=None):
    parser=argparse.ArgumentParser();parser.add_argument('--stop',action='store_true');parser.add_argument('--no-browser',action='store_true');args=parser.parse_args(argv)
    RUNTIME.mkdir(parents=True,exist_ok=True)
    state_path=RUNTIME/'supervisor.json'
    try: existing=request('/status')
    except Exception: existing=None
    if existing:
        if existing.get('root')!=str(ROOT) or existing.get('application')!=TITLE: raise RuntimeError('다른 프로젝트가 제어 포트를 사용 중입니다. 해당 앱에서 종료하세요.')
        if args.stop:
            state=json.loads(state_path.read_text(encoding='utf-8'));request('/stop',state['token']);return 0
        if existing.get('ready') and health(API) and health(WEB):
            if not args.no_browser: webbrowser.open(WEB)
            return 0
        raise RuntimeError('대시보드가 시작 중입니다. 잠시 후 다시 실행하세요.')
    if args.stop: return 0
    load_environment()
    if not (ROOT/'terminal/.next/BUILD_ID').is_file(): raise RuntimeError('먼저 setup.ps1을 실행하세요. 프로덕션 빌드가 없습니다.')
    npm=shutil.which('npm.cmd' if os.name=='nt' else 'npm')
    if not npm: raise RuntimeError('Node.js/npm 설치를 확인하세요.')
    api_port=urlparse(API).port;web_port=urlparse(WEB).port
    if not all(available(p) for p in (api_port,web_port)): raise RuntimeError('포트 8000 또는 3000이 사용 중입니다. 해당 프로그램을 직접 종료하세요.')
    stopped=threading.Event(); ready=threading.Event(); token=secrets.token_urlsafe(32)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def send(self,payload,status=200):
            self.send_response(status);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(json.dumps(payload).encode())
        def do_GET(self):
            self.send({'application':TITLE,'root':str(ROOT),'ready':ready.is_set()}) if self.path=='/status' else self.send({},404)
        def do_POST(self):
            if self.path!='/stop' or not secrets.compare_digest(self.headers.get('X-Instance-Token',''),token): self.send({},403);return
            stopped.set();self.send({'stopping':True})
    server=HTTPServer(('127.0.0.1',CONTROL_PORT),Handler)
    state_path.write_text(json.dumps({'token':token}),encoding='utf-8')
    try: state_path.chmod(0o600)
    except OSError: pass
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    children=[];logs=[]
    try:
        commands=[('api',[sys.executable,'-m','uvicorn','services.api.app:app','--host','127.0.0.1','--port',str(api_port)],ROOT),('scheduler',[sys.executable,'-m','services.runtime.scheduler'],ROOT),('frontend',[npm,'run','start','--','--port',str(web_port)],ROOT/'terminal')]
        for name,command,cwd in commands:
            log=(RUNTIME/f'{name}.log').open('ab');logs.append(log)
            child=subprocess.Popen(command,cwd=cwd,stdout=log,stderr=log,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0,start_new_session=os.name!='nt')
            child._owned_process_group=os.name!='nt'
            children.append(child)
        wait_healthy(API,children);wait_healthy(WEB,children);ready.set()
        if not args.no_browser: webbrowser.open(WEB)
        while not stopped.wait(.5):
            if any(p.poll() is not None for p in children): raise RuntimeError('실행 구성요소가 종료되었습니다. 로그를 확인하세요.')
    finally:
        ready.clear();stop_owned(children);server.shutdown();server.server_close();state_path.unlink(missing_ok=True)
        for log in logs: log.close()
    return 0


if __name__=='__main__':
    try: raise SystemExit(main())
    except KeyboardInterrupt: pass
    except Exception as exc:
        # Only controlled messages here; never dump environment or provider response bodies.
        message=str(exc) if isinstance(exc,RuntimeError) else '대시보드를 시작할 수 없습니다. 설치 상태와 로컬 포트를 확인하세요.'
        RUNTIME.mkdir(parents=True,exist_ok=True);(RUNTIME/'launcher-error.log').write_text(message,encoding='utf-8')
        if os.name=='nt':
            import ctypes
            ctypes.windll.user32.MessageBoxW(0,message,TITLE,0x10)
        elif sys.stderr: print(message,file=sys.stderr)
        raise SystemExit(1)

