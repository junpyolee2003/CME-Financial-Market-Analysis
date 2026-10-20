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
    def test_listing_year_blank_with_verified_final_date(self):
        row=dict(BASE,LstngYr='')
        self.assertEqual(validate_master(row,'MNQZ26',NOW,NOW,require_entry_window=False)['contract'],'MNQZ26')
    def test_listing_month_blank_with_verified_final_date(self):
        row=dict(BASE,LstngM='')
        self.assertEqual(validate_master(row,'MNQZ26',NOW,NOW,require_entry_window=False)['contract'],'MNQZ26')
    def test_both_listings_absent_but_final_date_must_match(self):
        row=dict(BASE,LstngYr='',LstngM='')
        self.assertEqual(validate_master(row,'MNQZ26',NOW,NOW,require_entry_window=False)['contract'],'MNQZ26')
        row['FnlDlDt']='20270318'
        with self.assertRaisesRegex(ValueError,'MNQ_EXPIRY_OR_ROLL_REQUIRES_REVIEW'):
            validate_master(row,'MNQZ26',NOW,NOW,require_entry_window=False)
    def test_mismatching_populated_listing_is_rejected(self):
        self.check('LstngM','9','MNQ_LISTED_EXPIRY_MISMATCH')
    def test_nonempty_malformed_listing_is_rejected(self):
        self.check('LstngM','not-a-month','MNQ_LISTED_EXPIRY_FORMAT_INVALID')
    def test_final_date_blank(self):
        self.check('FnlDlDt','','MNQ_FINAL_TRADE_DATE_FORMAT_INVALID')
    def test_tick_blank(self):
        self.check('UntPrc','','MNQ_MASTER_TICK_FORMAT_INVALID')
    def test_real_ls_listing_month_futures_code(self):
        row=dict(BASE,LstngM='Z')
        self.assertEqual(validate_master(row,'MNQZ26',NOW,NOW,require_entry_window=False)['contract'],'MNQZ26')
    def test_other_month_code_rejected(self):
        self.check('LstngM','U','MNQ_LISTED_EXPIRY_MISMATCH')
    def test_valid_contract(self):
        self.assertEqual(validate_master(dict(BASE),'MNQZ26',NOW,NOW,require_entry_window=False)['contract'],'MNQZ26')

if __name__=='__main__':unittest.main()
