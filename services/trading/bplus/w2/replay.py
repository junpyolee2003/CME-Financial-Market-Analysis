"""Frozen actual MNQ replay through managed storage, never a forward study."""
import argparse
import json
from pathlib import Path
from ..w1.replay import run as w1_run
from ..validation import content_hash
from .coordinator import ManagedRuntime
from .storage import SafeSQLite

EXPECTED_CORE = '5205eea4e7981583399cf2fbaacca97b6881b6610243d559691a94bbe594cd57'
EXPECTED_FORECAST = 'df33ee7150e5f897d74a6a94023cda89a6d7de423941601bbebdcfaf7f0bd1d9'


def run(study, archive, out, *, limit=None):
    study, archive, out = map(Path, (study, archive, out))
    plan = json.loads((study/'plan.json').read_text())
    def factory(path, **kwargs):
        return ManagedRuntime(path, **kwargs, initialize=True,
            source_hash=plan['source_data_hash'], model_policy_hash=content_hash(plan))
    result = w1_run(study, archive, out, limit=limit, runtime_factory=factory)
    matches = dict(core=result['core_result_hash'] == EXPECTED_CORE,
                   forecast=result['forecast_trajectory_hash'] == EXPECTED_FORECAST)
    if limit is None and not all(matches.values()):
        raise AssertionError('W2_FROZEN_W1_REPLAY_TRAJECTORY_CHANGED')
    store = SafeSQLite(out/'RETROSPECTIVE.sqlite3')
    snapshot = store.backup_snapshot(out/'snapshot.sqlite3')
    restored = SafeSQLite.restore_snapshot(out/'snapshot.sqlite3', out/'restore_qa.sqlite3', review_approved=True)
    receipt = dict(version='w2.actual_replay.v1', role='RETROSPECTIVE',
        replay=result, complete_replay=limit is None, frozen_w1_equivalence=matches,
        storage_integrity=store.integrity(), snapshot=snapshot,
        offline_restore_integrity=restored.integrity(),
        new_model_fits=0, real_forward_observations=0, approved_models=0,
        external_account_requests=0, external_order_requests=0,
        cloud_state='CLOUD_HOSTING_PENDING_COUPON', execution_permitted=False)
    receipt['report_hash'] = content_hash(receipt)
    (out/'w2_report.json').write_text(json.dumps(receipt, indent=2)+'\n')
    return receipt


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ('study', 'archive', 'out'):
        parser.add_argument('--'+field, type=Path, required=True)
    parser.add_argument('--limit', type=int)
    args = parser.parse_args()
    print(json.dumps(run(args.study, args.archive, args.out, limit=args.limit), indent=2))
