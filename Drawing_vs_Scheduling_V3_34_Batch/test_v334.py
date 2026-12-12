import os, unittest
from unittest.mock import patch
from page_cache import scoped, derived
from test_v333 import Page

class DerivedTests(unittest.TestCase):
    def test_reuse_and_rotation(self):
        calls=[]
        @derived
        def transform(p, mode=True):
            calls.append((p.rotation,mode));return (p.rotation,mode)
        p=Page(object(),0)
        @scoped
        def run():
            self.assertEqual(transform(p),transform(p))
            transform(p,False);p.rotation=90;transform(p)
            return {}
        with patch.dict(os.environ,{'QC_CACHE_PAGES':'2','QC_DERIVED_CACHE':'1'}):
            report=run()
        self.assertEqual(len(calls),3)
        self.assertEqual(report['performance_profiles']['run']['derived_transform_hits'],1)
    def test_disable(self):
        calls=[]
        @derived
        def transform(p):calls.append(p.number);return p.number
        p=Page(object(),0)
        @scoped
        def run():transform(p);transform(p)
        with patch.dict(os.environ,{'QC_DERIVED_CACHE':'0'}):run()
        self.assertEqual(len(calls),2)
