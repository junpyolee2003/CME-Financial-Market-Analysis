"""No-network tests for the validated macro/news -> SHADOW adapter."""
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
import pandas as pd

from scripts.work15_macro_news_shadow_ingest import prepare,run


class MacroNewsShadowIngestTests(TestCase):
    def test_missing_files_cannot_enter_shadow(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)
            rows,result=prepare(p/'missing-macro.jsonl',p/'missing-news.jsonl',
                                pd.Timestamp('2026-10-25T01:00:00Z'))
            self.assertEqual(rows,[])
            self.assertEqual(result['status'],'BLOCKED')
            self.assertFalse(result['execution_permitted'])

    def test_commit_without_valid_provenance_does_not_post(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)
            with patch('urllib.request.urlopen') as post:
                result=run(p/'macro.jsonl',p/'news.jsonl',
                           pd.Timestamp('2026-10-25T01:00:00Z'),
                           't'*40,dry_run=False)
                post.assert_not_called()
            self.assertEqual(result['status'],'BLOCKED')

    def test_macro_only_does_not_require_duplicate_news_file(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'macro.jsonl'
            p.write_text('')
            rows,result=prepare(p,None,pd.Timestamp('2026-10-25T01:00:00Z'))
            self.assertEqual(rows,[])
            self.assertEqual(result['reason'],'MISSING_VERIFIED_MACRO_SERIES')

    def test_research_only_alfred_snapshot_is_not_falsely_certified(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'macro.jsonl'
            p.write_text('{"series":"CPIAUCSL","observed_value":336.298,"work15_macro_vintage_verified":false}\\n')
            rows,result=prepare(p,None,pd.Timestamp('2026-10-25T01:00:00Z'))
            self.assertEqual(rows,[])
            self.assertEqual(result['reason'],'UNVERIFIED_MACRO_INPUT')

    def test_dry_run_never_posts_even_with_complete_input(self):
        rows=[{'kind':'macro','series':'CPIAUCSL'}, {'kind':'news'}]
        with patch('scripts.work15_macro_news_shadow_ingest.prepare',
                   return_value=(rows,{'status':'READY_FOR_READONLY_RESEARCH_INGEST'})):
            with patch('urllib.request.urlopen') as post:
                result=run(None,None,pd.Timestamp.now(tz='UTC'),'t'*40)
                post.assert_not_called()
                self.assertEqual(result['status'],'READY_FOR_READONLY_RESEARCH_INGEST')
