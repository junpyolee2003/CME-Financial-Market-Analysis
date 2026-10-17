import pytest
from services.trading.bplus.evidence.clock_alignment import hypothesis_close,compare_exports


def export(symbol='NQZ26',label='20261016160000',**patch):
 r={'symbol':symbol,'provider_local_label':label,'close':'100','source_received_at_utc':'2026-10-17T12:46:27Z','quarantined':False}|patch
 return {'symbol':symbol,'records':[r]}


def test_explicit_clock_hypothesis_not_attested_and_start_vs_end():
 assert hypothesis_close('20261016160000').isoformat()=='2026-10-16T21:00:00+00:00'
 assert hypothesis_close('20261016160000',bar_label='START').isoformat()=='2026-10-16T21:01:00+00:00'
 r=compare_exports(export(),export('MNQZ26',close='99.75'))
 assert r['shared_completed_labels']==1 and r['rows'][0]['nq_minus_mnq_points']=='0.25'
 assert not r['rows'][0]['same_instant_verified'] and not r['official_clock_verified']


@pytest.mark.parametrize('label',['20261101013000','20260308023000'])
def test_dst_ambiguity_and_nonexistent_minute_never_guessed(label):
 with pytest.raises(ValueError,match='DST'):hypothesis_close(label)


def test_expiry_partial_quarantine_gaps_and_backfill_not_live():
 with pytest.raises(ValueError,match='EXPIRY'):compare_exports(export(),export('MNQH27'))
 assert compare_exports(export(quarantined=True),export('MNQZ26'))['shared_completed_labels']==0
 assert compare_exports(export(source_received_at_utc='2026-10-16T20:59:59Z'),export('MNQZ26'))['shared_completed_labels']==0
 assert compare_exports(export(),export('MNQZ26',label='20261016155900'))['shared_completed_labels']==0
 q=export();q['records']*=2
 with pytest.raises(ValueError,match='DUPLICATE'):compare_exports(q,export('MNQZ26'))
