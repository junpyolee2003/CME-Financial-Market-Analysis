import unittest
from datetime import date
from services.trading.bplus.work15.contract_calendar import contract_calendar

class ContractCalendarTests(unittest.TestCase):
    def test_2026_december(self):
        value = contract_calendar("MNQZ26", date(2026, 10, 19))
        self.assertEqual(value["standard_expiry_date"], "2026-12-18")
        self.assertEqual(value["customary_roll_date"], "2026-12-14")
        self.assertEqual(value["status"], "PRE_ROLL_RESEARCH_ONLY")
        self.assertFalse(value["contract_roll_verified"])
        self.assertFalse(value["execution_permitted"])
    def test_roll_day(self):
        self.assertEqual(contract_calendar("MNQZ26", date(2026, 12, 14))["status"], "ROLL_REVIEW_BLOCK")
    def test_expiry(self):
        self.assertEqual(contract_calendar("MNQZ26", date(2026, 12, 18))["status"], "EXPIRED_BLOCK")
    def test_march_2027(self):
        value=contract_calendar("MNQH27", date(2026, 12, 14))
        self.assertEqual(value["standard_expiry_date"], "2027-03-19")
        self.assertEqual(value["customary_roll_date"], "2027-03-15")
    def test_invalid(self):
        for name in ("NQZ26", "MNQF26", "MNQZ2026", "MNQZ26 "):
            with self.assertRaises(ValueError):
                contract_calendar(name, date(2026, 10, 19))
if __name__ == "__main__":
    unittest.main()
