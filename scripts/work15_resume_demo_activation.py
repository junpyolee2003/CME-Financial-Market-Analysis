"""Resume the existing Work15 LS DEMO deployment without redundant restarts.

No training, simulated fills, broker test orders, or broker/risk bypass.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import pwd
import re
import sys
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import work15_deploy_operational_wiring as deploy

WAIT_SECONDS = 240


def wired(ai, receiver):
    return (ai.get('WORK15_BROKER_READ_RUNTIME') == '1'
            and ai.get('WORK15_ENTRY_DEPLOY_LOCK') == '1'
            and receiver.get('WORK15_OVC_PRIMARY') == '1'
            and ai.get('WORK15_SHARED_DEMO_TOKEN_FILE')
            and ai.get('WORK15_SHARED_DEMO_TOKEN_FILE') == receiver.get('WORK15_SHARED_DEMO_TOKEN_FILE'))


def broker_flat_ready(state):
    b = state.get('broker_runtime') or {}
    return (b.get('status') == 'BROKER_EVIDENCE_VERIFIED'
            and (b.get('protection') or {}).get('status') == 'FLAT_CONFIRMED'
            and b.get('unknown_commands') == 0
            and (b.get('execution_stream_evidence') or {}).get('ready') is True)


def recoverable(state, diag):
    if diag.get('circuit_state') != {'status': 'OPEN', 'reason': 'INTERNAL_SERVICE_ERROR'}:
        return False
    b = state.get('broker_runtime') or {}
    return (broker_flat_ready(state)
            and state.get('accepted_mnq_bars_fresh') is True
            and b.get('observed_at'))


def main():
    if os.geteuid() != 0:
        raise RuntimeError('LOCAL_SYSTEMD_ACCESS_REQUIRED')
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    for unit in deploy.UNITS:
        if deploy.shell('systemctl', 'is-active', unit) != 'active':
            raise RuntimeError('EXISTING_SERVICE_NOT_ACTIVE_' + unit.replace('-', '_').upper())
    ai = deploy.environment('work15-ai')
    receiver = deploy.environment('work15-shadow-receiver')
    if ai.get('WORK15_ENTRY_DEPLOY_LOCK') == '0':
        raise RuntimeError('ENTRY_ALREADY_UNLOCKED_DO_NOT_REPEAT_ACTIVATION')
    if not wired(ai, receiver):
        print('EXISTING_WIRING_INCOMPLETE_USING_PRIOR_DEPLOYMENT', flush=True)
        previous = sys.argv
        try:
            sys.argv = [previous[0], '--activate-approved-demo']
            deploy.main()
        finally:
            sys.argv = previous
        return

    token = ai.get('WORK15_SERVICE_TOKEN', '')
    if len(token) < 32:
        raise RuntimeError('EXISTING_SERVICE_TOKEN_MISSING')
    if not re.fullmatch('[0-9a-f]{64}', ai.get('WORK15_EXPECTED_ACCOUNT_SHA256', '')):
        raise RuntimeError('EXISTING_ACCOUNT_HASH_REQUIRED')
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}), deploy.NoRedirect())

    def request(route, body=None):
        req = urllib.request.Request(
            'http://127.0.0.1:8765' + route,
            data=json.dumps(body).encode() if body is not None else None,
            headers={'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'},
        )
        with client.open(req, timeout=15) as response:
            return response.status, json.load(response)

    print('EXISTING_WIRING_REUSED_NO_INITIAL_SERVICE_RESTART', flush=True)
    deadline = time.monotonic() + WAIT_SECONDS
    last = None
    while time.monotonic() < deadline:
        try:
            _, state = request('/v1/operations/status')
            _, diag = request('/v1/programgarden/diagnostics')
            b = state.get('broker_runtime') or {}
            circuit = diag.get('circuit_state')
            if circuit and circuit != {'status': 'OPEN', 'reason': 'INTERNAL_SERVICE_ERROR'}:
                raise RuntimeError('UNRELATED_RESEARCH_CIRCUIT_PRESERVED')
            if recoverable(state, diag):
                _, recovery = request('/v1/operations/recover-known-internal-error',
                                      {'expected_reason': 'INTERNAL_SERVICE_ERROR'})
                print('KNOWN_ERROR_RECOVERY', recovery.get('status'), flush=True)
                if recovery.get('status') != 'KNOWN_INTERNAL_ERROR_RECOVERED':
                    raise RuntimeError('KNOWN_ERROR_RECOVERY_NOT_COMPLETED')
                continue
            if (broker_flat_ready(state) and not circuit
                    and diag.get('model_release_status') == 'ACTIVE'
                    and diag.get('inference_present') is True
                    and not diag.get('inference_blockers')
                    and (state.get('control') or {}).get('workflow_active') is False):
                username = deploy.shell('systemctl', 'show', 'work15-shadow-receiver',
                                        '--property=User', '--value')
                identity = pwd.getpwnam(username or 'root')
                runtime_dir = ROOT / 'data/runtime/competition2026'
                print('LIVE_EVIDENCE_READY_SIGNING_EXISTING_DEMO_SCOPE', flush=True)
                deploy.activate_approved_demo(request, ai, runtime_dir, identity)
                return
            observation = (str(b.get('status')), str((b.get('protection') or {}).get('status')),
                           str(diag.get('operational_bar_count')),
                           str((circuit or {}).get('reason')),
                           str(diag.get('inference_present')),
                           str(diag.get('inference_blockers')))
            if observation != last:
                print('WAITING_FOR_LIVE_READINESS', ' | '.join(observation), flush=True)
                last = observation
        except urllib.error.HTTPError as exc:
            print('WAITING_HTTP', exc.code, flush=True)
        except (urllib.error.URLError, TimeoutError):
            print('WAITING_FOR_EXISTING_LOCAL_API', flush=True)
        time.sleep(5)
    _, state = request('/v1/operations/status')
    _, diag = request('/v1/programgarden/diagnostics')
    print('PENDING_OPERATIONAL_BLOCKERS', json.dumps({
        'blockers': state.get('blockers'),
        'broker_status': (state.get('broker_runtime') or {}).get('status'),
        'broker_blockers': (state.get('broker_runtime') or {}).get('blockers'),
        'research_circuit': diag.get('circuit_state'),
        'inference_blockers': diag.get('inference_blockers'),
    }, ensure_ascii=False), flush=True)
    raise RuntimeError('LIVE_ACTIVATION_PRECONDITIONS_NOT_MET_LOCK_RETAINED')


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        msg = str(exc)
        code = msg if type(exc) is RuntimeError and msg.replace('_', '').isalnum() else type(exc).__name__.upper()
        print('FINAL_DEMO_BLOCKED', code, flush=True)
        raise SystemExit(1)
