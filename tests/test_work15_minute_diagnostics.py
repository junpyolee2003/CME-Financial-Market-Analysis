"""Offline fail-closed diagnostics tests; no brokerage network."""
import unittest
from datetime import datetime,timedelta,timezone
from services.trading.bplus.minute_diagnostics import MinuteDiagnostics
from services.trading.bplus.work15.features import validate_observation

UTC=timezone.utc
def tick(at,price="24000",size="1",cum="1"):
    k=at.astimezone(__import__("zoneinfo").ZoneInfo("Asia/Seoul"))
    return {"header":{"tr_cd":"OVC"},"body":{
        "symbol":"MNQZ26","curpr":price,"kordate":k.strftime("%Y%m%d"),
        "kortm":k.strftime("%H%M%S"),"ovsdate":"20261019","trdq":size,"totq":cum}}

class MinuteTests(unittest.TestCase):
    def setUp(self):
        self.start=datetime(2026,10,19,0,0,tzinfo=UTC)
        self.d=MinuteDiagnostics("MNQZ26")
        self.d.connect(self.start)
    def test_no_partial(self):
        self.assertEqual(self.d.candidate(self.start+timedelta(minutes=1),self.start+timedelta(seconds=65))["status"],"BLOCKED")
    def test_offline_candidate_not_certified(self):
        # Sustained 15-second arrivals avoid triggering the intentional >20s gap guard.
        for i, seconds in enumerate((2,17,32,47,62), start=1):
            at=self.start+timedelta(seconds=seconds)
            self.assertEqual(self.d.add(tick(at,cum=str(i)),at)["status"],"ACCEPTED")
        b=self.start+timedelta(seconds=62)
        out=self.d.candidate(self.start+timedelta(minutes=1),b+timedelta(seconds=2))
        self.assertEqual(out["status"],"UNCERTIFIED_CANDIDATE")
        self.assertFalse(out["provider_clock_verified"])
        self.assertFalse(out["execution_permitted"])
    def test_duplicate(self):
        a=self.start+timedelta(seconds=2)
        self.d.add(tick(a),a)
        self.assertEqual(self.d.add(tick(a),a)["status"],"DUPLICATE")
    def test_counter_gap(self):
        a=self.start+timedelta(seconds=2)
        b=self.start+timedelta(seconds=3)
        self.d.add(tick(a),a)
        self.d.add(tick(b,cum="4"),b)
        self.assertEqual(self.d.candidate(self.start+timedelta(minutes=1),self.start+timedelta(seconds=65))["status"],"BLOCKED")
    def test_cumulative_baseline_across_minutes(self):
        # Start observing in a previous minute, then capture a full minute.
        for cum,sec in zip((97,98,99,100),(2,17,32,47)):
            before=self.start+timedelta(seconds=sec)
            self.d.add(tick(before,cum=str(cum)),before)
        for i, sec in enumerate((62,77,92,107,122),start=1):
            at=self.start+timedelta(seconds=sec)
            self.assertEqual(self.d.add(tick(at,cum=str(100+i)),at)["status"],"ACCEPTED")
        out=self.d.candidate(self.start+timedelta(minutes=2),self.start+timedelta(seconds=124))
        self.assertEqual(out["status"],"UNCERTIFIED_CANDIDATE")
        self.assertEqual(out["sum_trdq"],4)
        self.assertEqual(out["baseline_totq"],100)
        self.assertEqual(out["first_totq"],101)
        self.assertEqual(out["last_totq"],104)
        self.assertEqual(out["totq_delta"],4)
        self.assertFalse(out["provider_clock_verified"])
    def test_no_baseline_does_not_invent_delta(self):
        for i,sec in enumerate((2,17,32,47,62),start=1):
            at=self.start+timedelta(seconds=sec)
            self.d.add(tick(at,cum=str(i)),at)
        out=self.d.candidate(self.start+timedelta(minutes=1),self.start+timedelta(seconds=64))
        self.assertEqual(out["status"],"UNCERTIFIED_CANDIDATE")
        self.assertIsNone(out["totq_delta"])
    def test_work15_guard(self):
        observation={"kind":"bar","contract":"MNQZ26","source":"LS_DEMO",
          "start_at":self.start.isoformat(),"received_at":(self.start+timedelta(minutes=1)).isoformat(),
          "completed":True,"actual_contract":True,"provider_clock_verified":False,
          "roll_verified":False,"open":24000,"high":24000,"low":24000,"close":24000,"volume":1}
        with self.assertRaisesRegex(ValueError,"CLOCK_OR_ROLL_NOT_VERIFIED"):
            validate_observation(observation,self.start+timedelta(minutes=2))
if __name__=="__main__":
    unittest.main()
