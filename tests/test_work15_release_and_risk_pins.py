import math
from pathlib import Path
import tempfile
import unittest
from services.trading.bplus.work15.signal_contract import ProgramGardenSignal,hold_signal
from services.trading.bplus.work15.model_releases import ModelReleaseRegistry,ReleaseBlocked,manifest_hash
from services.trading.bplus.work15.ls_broker_command_journal import BrokerCommandJournal,JournalBlocked
from services.trading.bplus.work15.pinned_protection import levels_for_confirmed_fill
from tests.test_work15_signal_service_regression import assets,CASE


class StableSignalTests(unittest.TestCase):
    def test_exact_seven_model_fields(self):
        self.assertEqual(set(hold_signal('MNQZ26')),
            {'signal','contract','quantity','command_id','stop_points','target_points'})
    def test_invalid_order_payloads_rejected(self):
        base=dict(signal='BUY',contract='MNQZ26',quantity=1,command_id='a'*64,
                  stop_points=10.,target_points=20.)
        for change in ({'quantity':True},{'quantity':0},{'quantity':-2},{'stop_points':math.inf},
                       {'signal':'HOLD'},{'contract':'NQZ26'}):
            with self.subTest(change=change),self.assertRaises(ValueError):
                ProgramGardenSignal(**dict(base,**change))

    def test_positive_multi_contract_signal_is_valid(self):
        result=ProgramGardenSignal(signal='BUY',contract='MNQZ26',quantity=3,
            command_id='a'*64,stop_points=10.,target_points=20.)
        self.assertEqual(result.quantity,3)


class ReleaseAndPinnedProtectionTests(unittest.TestCase):
    def test_release_cas_and_existing_position_plan_survive_rollback_restart(self):
        with tempfile.TemporaryDirectory() as root:
            registry=ModelReleaseRegistry(Path(root)/'work15_models.sqlite')
            for name in ('A','B'):
                path=assets(root,name)
                registry.register(release_id=name,assets=path,
                    expected_manifest_sha256=manifest_hash(path),case_id=CASE,source_commit='a'*40)
            registry.activate('A',expected_current=None)
            journal_path=Path(root)/'work15_broker.sqlite'
            journal=BrokerCommandJournal(journal_path)
            plan=dict(contract='MNQZ26',side='BUY',quantity=1,stop_points=10.1,
                target_points=20.1,horizon_minutes=240,inference_id='entry-inference-long-enough',
                feature_hash='f'*64,model_release_id='A',model_release_hash='a'*64)
            journal.pin_entry_risk('e'*64,plan)
            with self.assertRaises(JournalBlocked):
                levels_for_confirmed_fill(journal,'e'*64,confirmed_fill_price=20000.)
            before=levels_for_confirmed_fill(journal,'e'*64,confirmed_fill_price=20000.,broker_fill_confirmed=True)
            self.assertEqual((before['stop_price'],before['target_price'],before['exit_side']),
                             (19990.,20020.,'SELL'))
            registry.activate('B',expected_current='A')
            with self.assertRaises(ReleaseBlocked):registry.activate('A',expected_current='A')
            registry.activate(None,expected_current='B',rollback=True)
            journal.close();journal=BrokerCommandJournal(journal_path)
            self.assertEqual(levels_for_confirmed_fill(journal,'e'*64,
                confirmed_fill_price=20000.,broker_fill_confirmed=True),before)
            self.assertTrue(journal.state()['kill'])
            with self.assertRaises(JournalBlocked):
                journal.pin_entry_risk('e'*64,dict(plan,stop_points=30.))
            self.assertEqual(journal.entry_risk('e'*64),plan)
            journal.close()
    def test_entry_boundary_pins_before_sdk_dispatch(self):
        import asyncio
        from unittest.mock import AsyncMock
        from tests.test_work15_research_order_bridge import sample,FakeBlock
        from services.trading.bplus.work15.research_order_bridge import candidate_from_inference,submit_candidate
        from services.trading.bplus.work15.ls_demo_sdk_adapter import LSDEMOAdapter
        from services.trading.bplus.work15.ls_live_admission import LiveAdmission
        with tempfile.TemporaryDirectory() as root:
            journal=BrokerCommandJournal(Path(root)/'work15_broker.sqlite')
            adapter=LSDEMOAdapter(journal)
            candidate=candidate_from_inference(sample(),expected_contract='MNQZ26')
            async def boundary(*args,**kwargs):
                self.assertEqual(journal.entry_risk(candidate.command_id)['stop_points'],candidate.stop_points)
                self.assertTrue(journal.state()['kill'])
                return {'transport_attempted':False}
            adapter.execute_with_attested_gate=AsyncMock(side_effect=boundary)
            result=asyncio.run(submit_candidate(candidate,sdk_block=FakeBlock(),
                attested_side_codes={'BUY':'1','SELL':'2'},adapter=adapter,
                admission=LiveAdmission(scope='LS_PAPER_ONLY',expected_contract='MNQZ26')))
            self.assertFalse(result['transport_attempted'])
            adapter.execute_with_attested_gate.assert_awaited_once()
            journal.close()
    def test_sell_plan_exits_buy(self):
        with tempfile.TemporaryDirectory() as root:
            journal=BrokerCommandJournal(Path(root)/'work15_broker.sqlite')
            plan=dict(contract='MNQZ26',side='SELL',quantity=1,stop_points=10.,
                target_points=20.,horizon_minutes=60,inference_id='confirmed-entry-long-enough',
                feature_hash='a'*64,model_release_id='B',model_release_hash='b'*64)
            journal.pin_entry_risk('f'*64,plan)
            r=levels_for_confirmed_fill(journal,'f'*64,confirmed_fill_price=20000.,broker_fill_confirmed=True)
            self.assertEqual((r['stop_price'],r['target_price'],r['exit_side']),(20010.,19980.,'BUY'))
            journal.close()


if __name__=='__main__':unittest.main()
