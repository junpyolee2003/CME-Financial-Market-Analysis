"""Work15 first integration boundary tests: no real API or SSH required."""
import asyncio
import unittest
from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock

from services.trading.bplus.work15.research_order_bridge import (
    ResearchSignalBlocked, candidate_from_inference, submit_candidate
)
from services.trading.bplus.work15.ls_demo_sdk_adapter import LSDEMOAdapter
from services.trading.bplus.work15.ls_live_admission import LiveAdmission


def sample(side="LONG"):
    now = datetime.now(timezone.utc)
    return {
        "generated_at": now.isoformat(),
        "valid_until": (now + timedelta(seconds=30)).isoformat(),
        "status": "INFERRED", "ready": True, "schema_version": "work15.http.v1",
        "execution_permitted": False, "approved_strategies": 0,
        "operational_quantity": 0, "inference_id": "inference-id-long-enough",
        "result": {
            "mode": "SHADOW", "execution_permitted": False, "decision_at": now.isoformat(),
            "source": {"kind": "LS_DEMO_SHADOW_RECEIPT", "contract": "MNQZ26", "last_completed_bar_at": now.isoformat()},
            "feature_hash": "a"*64, "model_hashes": [{"sha256": "b"*64}],
            "research_signal": {"side": side, "stop_points": 10.0, "target_points": 20.0, "horizon_minutes": 240},
        },
    }


class FakeBlock:
    def model_dump(self, mode="python"):
        return {"IsuCodeVal": "MNQZ26", "FutsOrdTpCode": "1", "BnsTpCode": "1", "OrdQty": 1}


class TestResearchOrderBridge(unittest.TestCase):
    def test_candidate_is_deterministic(self):
        a = candidate_from_inference(sample(), expected_contract="MNQZ26")
        b = candidate_from_inference(sample(), expected_contract="MNQZ26")
        self.assertEqual(a, b)
        self.assertEqual(a.quantity, 1)
        self.assertEqual(a.side, "BUY")


    def test_internal_datetime_envelope(self):
        from datetime import datetime, timezone, timedelta
        response=sample()
        response["generated_at"]=datetime.now(timezone.utc)
        response["valid_until"]=response["generated_at"]+timedelta(seconds=30)
        candidate=candidate_from_inference(response, expected_contract="MNQZ26")
        self.assertEqual(candidate.quantity,1)

    def test_hold_makes_no_order(self):
        self.assertIsNone(candidate_from_inference(sample("HOLD"), expected_contract="MNQZ26"))

    def test_invalid_source_and_research_policy_blocked(self):
        for key, value in [
            ("execution_permitted", True),
            ("operational_quantity", 1),
        ]:
            with self.subTest(key=key):
                s = sample()
                s[key] = value
                with self.assertRaises(ResearchSignalBlocked):
                    candidate_from_inference(s, expected_contract="MNQZ26")
        with self.assertRaises(ResearchSignalBlocked):
            candidate_from_inference(sample(), expected_contract="MNQH27")

    def test_no_admission_cannot_dispatch(self):
        candidate = candidate_from_inference(sample(), expected_contract="MNQZ26")
        adapter = LSDEMOAdapter(journal=None)
        adapter.execute_with_attested_gate = AsyncMock()
        with self.assertRaises(ResearchSignalBlocked):
            asyncio.run(submit_candidate(candidate, sdk_block=FakeBlock(), attested_side_codes={"BUY":"1","SELL":"2"}, adapter=adapter, admission=LiveAdmission()))
        adapter.execute_with_attested_gate.assert_not_awaited()

    def test_wrong_side_cannot_dispatch(self):
        candidate = candidate_from_inference(sample("SHORT"), expected_contract="MNQZ26")
        adapter = LSDEMOAdapter(journal=None)
        adapter.execute_with_attested_gate = AsyncMock()
        with self.assertRaises(ResearchSignalBlocked):
            asyncio.run(submit_candidate(candidate, sdk_block=FakeBlock(), attested_side_codes={"BUY":"1","SELL":"2"}, adapter=adapter, admission=LiveAdmission(scope="LS_PAPER_ONLY",expected_contract="MNQZ26")))
        adapter.execute_with_attested_gate.assert_not_awaited()

    def test_invalid_protection_never_pins_or_dispatches(self):
        from dataclasses import replace
        from unittest.mock import MagicMock
        base=candidate_from_inference(sample(),expected_contract="MNQZ26")
        for changed in (replace(base,target_points=float("nan")),
                        replace(base,stop_points=0),
                        replace(base,horizon_minutes=0)):
            with self.subTest(changed=changed):
                journal=MagicMock()
                adapter=LSDEMOAdapter(journal=journal)
                adapter.execute_with_attested_gate=AsyncMock()
                with self.assertRaisesRegex(ResearchSignalBlocked,"CANDIDATE_PROTECTION_INVALID"):
                    asyncio.run(submit_candidate(
                        changed,sdk_block=FakeBlock(),
                        attested_side_codes={"BUY":"1","SELL":"2"},
                        adapter=adapter,
                        admission=LiveAdmission(scope="LS_PAPER_ONLY",expected_contract="MNQZ26")))
                journal.pin_entry_risk.assert_not_called()
                adapter.execute_with_attested_gate.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
