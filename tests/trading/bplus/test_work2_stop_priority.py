"""Deterministic regression for CI's bootstrap/deadline/STOP race."""
import json,time
import pytest
from services.trading.bplus.w3 import supervisor


@pytest.mark.parametrize('operator_stop',[False,True])
def test_stop_checked_even_when_bootstrap_exhausts_deadline(tmp_path,monkeypatch,operator_stop):
    original=supervisor.open_runtime;observed=[]
    def slow_bootstrap(*args,**kwargs):
        runtime=original(*args,**kwargs)
        time.sleep(.04)
        def forbidden_heartbeat(now):
            observed.append(now);raise AssertionError('HEARTBEAT_AFTER_EXPIRED_FINITE_BUDGET')
        runtime.heartbeat=forbidden_heartbeat
        return runtime
    monkeypatch.setattr(supervisor,'open_runtime',slow_bootstrap)
    stop=tmp_path/'STOP'
    if operator_stop:stop.touch()
    status=tmp_path/'status.json'
    r=supervisor.supervise(tmp_path/'new.db',owner='work2-test',seconds=.01,
        status_path=status,stop_path=stop,initialize=True,source_hash='a'*64,model_policy_hash='b'*64)
    assert r['reason']==('OPERATOR_STOP' if operator_stop else 'FINITE_DEADLINE')
    assert not observed and r['execution_permitted'] is False and r['G_INT3']=='BLOCKED'
    assert json.loads(status.read_text())['state']=='STOPPED'
