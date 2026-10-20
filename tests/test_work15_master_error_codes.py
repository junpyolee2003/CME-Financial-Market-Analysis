"""Malformed o3105 master fields get stable safe error codes; no live network."""
import unittest
from datetime import datetime,timezone
from services.trading.bplus.work15.ovc_primary import validate_master

NOW=datetime(2026,10,20,tzinfo=timezone.utc)
BASE={'Symbol':'MNQZ26','ExchCd':'CME','UntPrc':'0.25','LstngYr':'2026','LstngM':'12','FnlDlDt':'20261218'}

class MasterErrorCodes(unittest.TestCase):
    def check(self,field,value,reason):
        row=dict(BASE);row[field]=value
        with self.assertRaisesRegex(ValueError,'^'+reason+'$'):
            validate_master(row,'MNQZ26',NOW,NOW,require_entry_window=False)
    def test_listing_year_blank(self):
        self.check('LstngYr','','MNQ_LISTED_EXPIRY_FORMAT_INVALID')
    def test_listing_month_blank(self):
        self.check('LstngM','','MNQ_LISTED_EXPIRY_FORMAT_INVALID')
    def test_final_date_blank(self):
        self.check('FnlDlDt','','MNQ_FINAL_TRADE_DATE_FORMAT_INVALID')
    def test_tick_blank(self):
        self.check('UntPrc','','MNQ_MASTER_TICK_FORMAT_INVALID')
    def test_valid_contract(self):
        self.assertEqual(validate_master(dict(BASE),'MNQZ26',NOW,NOW,require_entry_window=False)['contract'],'MNQZ26')

if __name__=='__main__':unittest.main()
