import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]


def test_runtime_source_has_no_research_regeneration_dependency():
    sources='\n'.join(p.read_text() for p in (ROOT/'services').rglob('*.py'))
    launcher=(ROOT/'scripts/launch_competition_dashboard.py').read_text()
    for forbidden in ['import pickle','joblib.load','run_part6','run_part7','data/modeling/part6b','data/modeling/part6c']:
        assert forbidden not in sources+launcher


def test_windows_setup_and_shortcut_contract():
    setup=(ROOT/'setup.ps1').read_text(encoding='utf-8-sig')
    shortcut=(ROOT/'scripts/install_dashboard_shortcut.ps1').read_text(encoding='utf-8-sig')
    launcher=(ROOT/'scripts/launch_competition_dashboard.py').read_text()
    assert 'npm.cmd run build' in setup and 'npm.cmd ci' in setup and 'Check-Exit' in setup
    assert 'if (-not (Test-Path -LiteralPath $taskEnv))' in setup
    assert 'CME 모의투자 대회용 대시보드.lnk' in shortcut
    assert 'launch_competition_dashboard.py' in shortcut and 'pythonw.exe' in shortcut
    assert "'run','start'" in launcher and "'run','dev'" not in launcher
    assert 'wait_healthy(API,children);wait_healthy(WEB,children)' in launcher
    scheduler=(ROOT/'services/runtime/scheduler.py').read_text()
    from services.runtime.automation_status import JOB_CONTRACTS
    from services.runtime.scheduler import SCHEDULES
    assert JOB_CONTRACTS["calendar"]["cadence_seconds"]==3600
    assert JOB_CONTRACTS["market"]["cadence_seconds"]==900
    assert JOB_CONTRACTS["fast_market"]["cadence_seconds"]==60
    assert JOB_CONTRACTS["regime"]["cadence_seconds"]==86400
    assert JOB_CONTRACTS["weather"]["cadence_seconds"]==86400
    assert {name:item.interval_seconds for name,item in SCHEDULES.items()}=={name:item["cadence_seconds"] for name,item in JOB_CONTRACTS.items()}
    assert "due={provider:0.0 for provider in SCHEDULES}" in scheduler
    assert 'stop_owned(children)' in launcher and 'taskkill' not in launcher
    assert 'C:\\Users\\' not in setup+shortcut+launcher


def test_fresh_checkout_without_ignored_research_files(tmp_path):
    names=subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard','-z'],cwd=ROOT).decode().split('\0')
    for name in names:
        if name and name.split('/')[0] in {'services','src','config','analysis','data'}:
            path=ROOT/name
            if path.is_file():
                target=tmp_path/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(path,target)
    assert not list(tmp_path.rglob('*.pkl'))
    assert not (tmp_path/'data/modeling/part6b').exists()
    code="""
import asyncio,httpx
from services.api.app import app
async def main():
 async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
  for path in ['health','macro/overview','dashboard/macro','models','calendar','portfolio/risk']+[f'assets/{a}/{kind}' for a in ['NQ','GC','SI','CL','NG'] for kind in ['state','forecast','strategy']]:
   r=await c.get('/api/v1/'+path)
   assert r.status_code==200,(path,r.status_code)
  for a in ['NQ','GC','SI','CL','NG']:
   data=(await c.get('/api/v1/charts/'+a+'_CONTINUOUS_RESEARCH')).json()
   assert len(data['bars'])>20 and not data['actual_contract']
asyncio.run(main())
"""
    env=os.environ.copy();env['PYTHONPATH']=str(tmp_path)
    for key in list(env):
        if key.endswith('_API_KEY'): env.pop(key)
    result=subprocess.run([sys.executable,'-c',code],cwd=tmp_path,env=env,capture_output=True,text=True,timeout=150)
    assert result.returncode==0,result.stderr[-2500:]


def test_production_supervisor_start_reuse_and_owned_shutdown(tmp_path):
    """Real API + scheduler + Next production on isolated loopback test ports."""
    import json
    import socket
    import time
    import urllib.request
    import pytest
    if not (ROOT/'terminal/.next/BUILD_ID').exists(): pytest.skip('Run npm run build before production lifecycle test')
    def port():
        with socket.socket() as s:
            s.bind(('127.0.0.1',0));return s.getsockname()[1]
    api_port,web_port,control=port(),port(),port()
    code=f"""
from pathlib import Path
from scripts import launch_competition_dashboard as m
m.API='http://127.0.0.1:{api_port}/api/v1/health'
m.WEB='http://127.0.0.1:{web_port}'
m.CONTROL_PORT={control}
m.RUNTIME=Path({str(tmp_path)!r})
m.webbrowser.open=lambda url: (m.RUNTIME/'browser-open-request.txt').write_text(url)
raise SystemExit(m.main([]))
"""
    env=os.environ.copy()
    for key in list(env):
        if key.endswith('_API_KEY') or key in {'SEC_USER_AGENT','PYTHON_API_HOST','PYTHON_API_PORT','NEXT_PUBLIC_API_BASE_URL'}: env.pop(key)
    env['DASHBOARD_PROVIDER_STATE_DIR']=str(tmp_path/'provider-state')
    log=(tmp_path/'test-supervisor.log').open('wb')
    child=subprocess.Popen([sys.executable,'-c',code],cwd=ROOT,env=env,stdout=log,stderr=log)
    try:
        ready=False;deadline=time.monotonic()+60
        while time.monotonic()<deadline and child.poll() is None:
            try:
                with urllib.request.urlopen(f'http://127.0.0.1:{control}/status',timeout=1) as response: ready=json.load(response)['ready']
                if ready: break
            except OSError: pass
            time.sleep(.2)
        assert ready,(tmp_path/'test-supervisor.log').read_text()
        assert (tmp_path/'browser-open-request.txt').read_text()==f'http://127.0.0.1:{web_port}'
        reused=subprocess.run([sys.executable,'-c',code],cwd=ROOT,env=env,capture_output=True,timeout=10)
        assert reused.returncode==0
        token=json.loads((tmp_path/'supervisor.json').read_text())['token']
        req=urllib.request.Request(f'http://127.0.0.1:{control}/stop',headers={'X-Instance-Token':token},method='POST')
        with urllib.request.urlopen(req,timeout=3) as response: assert json.load(response)['stopping']
        assert child.wait(timeout=20)==0
        for p in [api_port,web_port,control]:
            with socket.socket() as s: assert s.connect_ex(('127.0.0.1',p))!=0
        assert not (tmp_path/'supervisor.json').exists()
    finally:
        if child.poll() is None:
            # Only the process this test owns; supervisor receives SIGINT for cleanup.
            import signal
            child.send_signal(signal.SIGINT)
            child.wait(timeout=20)
        log.close()
