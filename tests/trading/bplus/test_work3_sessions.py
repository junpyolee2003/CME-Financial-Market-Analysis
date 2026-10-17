from services.trading.bplus.evidence.work3_sessions import equity_roll_rows,session_evidence_eligible,chicago_dst_examples
import pytest


def test_customary_roll_is_not_observed_chain():
    rows=equity_roll_rows('<tr><td>2026</td><td>12</td><td>12/18</td><td>12/14</td><td>12/11</td><td>12/7</td></tr>')
    assert rows[0]['customary_roll_date']=='2026-12-14'
    assert rows[0]['expiry_date']=='2026-12-18' and not rows[0]['continuous_nq_verified']
    with pytest.raises(ValueError):equity_roll_rows('<tr>No dated roll</tr>')


def test_wrong_venue_document_kind_date_clock_never_certifies_session():
    row={'kind':'PRODUCT_DATED_TRADING_SESSION','venue':'CME_GLOBEX','contracts':['NQZ26','MNQZ26'],
      'session_dates':['2026-10-12'],'official_source_verified':True,'provider_clock_attested':True,'conflicting_rules_resolved':True}
    def valid(r):return session_evidence_eligible(r,contract='NQZ26',session_date='2026-10-12')
    assert valid(row)  # synthetic predicate QA, no actual attestation supplied
    for bad in ({'venue':'BROKERTEC'},{'kind':'SETTLEMENT'},{'session_dates':['2026-10-13']},
                {'provider_clock_attested':False},{'conflicting_rules_resolved':False},{'contracts':['MNQZ26']}):
        assert not valid({**row,**bad})


def test_spring_and_fall_zone_arithmetic_does_not_certify_ls():
    rows=chicago_dst_examples()
    assert [r['utc'][11:16] for r in rows]==['22:00','21:00','21:00','22:00']
    assert all(r['role']=='TZDATABASE_COMPUTATION_NOT_LS_TIME_ATTESTATION' for r in rows)


def test_join_forces_false_execution_lock_even_if_old_source_field_absent(tmp_path):
    from tests.trading.bplus.test_work3_market import bundle
    from services.trading.bplus.evidence.work3_market import read_bundle,frame,completed_frames,attach_nq
    path,expected=bundle(tmp_path);objects,_=read_bundle(path,expected)
    mnq=frame(objects['MNQZ26']).drop(columns=['execution_permitted'])
    joined=attach_nq(mnq,completed_frames(frame(objects['NQZ26'])),mode='EXPLORATORY_RETROSPECTIVE')
    assert not joined.execution_permitted.any()
