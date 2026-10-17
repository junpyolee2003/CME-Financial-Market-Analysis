"""Finite local FakeBroker replay. Input is a bounded operator-provided JSON plan.

Plan: {role: RETROSPECTIVE|SYNTHETIC_QA, steps: [{history: [Bar...],
at: UTC, id: unique, submit: bool, news: optional snapshot}]}. No external I/O.
An existing ledger is resumed with the same pinned role after its owner lease.
"""
import argparse
import json
from services.trading.bplus.integration.files import read_json, parse_bars
from services.trading.bplus.integration.paper_session import PaperSession


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--plan',required=True);p.add_argument('--ledger',required=True)
    p.add_argument('--initialize',action='store_true');a=p.parse_args()
    plan=read_json(a.plan);steps=plan['steps']
    if not isinstance(steps,list) or not 1<=len(steps)<=1000 or plan['role'] not in ('RETROSPECTIVE','SYNTHETIC_QA'):
        raise ValueError('BOUNDED_EXPLICIT_REPLAY_PLAN_REQUIRED')
    session=PaperSession(a.ledger,now=steps[0]['at'],initialize=a.initialize,role=plan['role'])
    for step in steps:
        if type(step.get('submit',False)) is not bool:
            raise ValueError('EXPLICIT_BOOLEAN_FAKE_SUBMISSION_REQUIRED')
        result=session.step(parse_bars(step['history'],asof=step['at']),now=step['at'],
            request_id=step['id'],news=step.get('news'),submit=step.get('submit',False))
        print(json.dumps(result['view'],sort_keys=True,allow_nan=False))


if __name__=='__main__':
    main()
