import unittest
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
from services.trading.bplus.work15.rest_research_pipeline import research_readiness
END=datetime(2026,10,19,7,10,tzinfo=timezone.utc)
def chart(t):
    z=t.astimezone(ZoneInfo("America/Chicago"))
    return {"local_date":z.strftime("%Y%m%d"),"local_time":z.strftime("%H%M%S"),
            "open":"24000","high":"24000.5","low":"23999.75","close":"24000.25","volume":"20"}
class ResearchReadinessTests(unittest.TestCase):
    def test_ready_only_as_research(self):
        result=research_readiness([chart(END)],[chart(END)],
            first_at=END+timedelta(seconds=30),
            second_at=END+timedelta(seconds=46))
        self.assertEqual(result["status"],"RESEARCH_INPUT_READY_NOT_MODEL_READY")
        self.assertFalse(result["model_inference_executed"])
        self.assertFalse(result["execution_permitted"])
        self.assertFalse(result["work15_production_admitted"])
    def test_revision_not_accepted(self):
        changed=chart(END);changed["close"]="24000.5"
        result=research_readiness([chart(END)],[changed],
            first_at=END+timedelta(seconds=30),
            second_at=END+timedelta(seconds=46))
        self.assertEqual(result["status"],"BLOCKED")
    def test_no_future_candle(self):
        result=research_readiness([chart(END+timedelta(minutes=1))],
            [chart(END+timedelta(minutes=1))],
            first_at=END+timedelta(seconds=30),
            second_at=END+timedelta(seconds=46))
        self.assertEqual(result["status"],"BLOCKED")
if __name__=="__main__":unittest.main()
