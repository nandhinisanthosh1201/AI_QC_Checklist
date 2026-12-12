import unittest, os
from unittest.mock import patch
from page_cache import scoped,text,drawings
class Page:
    def __init__(self,parent,n):self.parent=parent;self.number=n;self.rotation=0;self.calls=0
    def get_text(self,*args,**kw):self.calls+=1;return (self.number,self.rotation,args,kw)
    def get_drawings(self):self.calls+=1;return []
class CacheTests(unittest.TestCase):
    def test_scope_and_rotation(self):
        p=Page(object(),1)
        @scoped
        def run():
            self.assertEqual(text(p,'words'),text(p,'words'));self.assertEqual(p.calls,1)
            text(p,'blocks');p.rotation=90;text(p,'words');self.assertEqual(p.calls,3)
            return {}
        with patch.dict(os.environ,{'QC_CACHE_PAGES':'2'}):run()
        text(p,'words');self.assertEqual(p.calls,4)
    def test_document_and_eviction(self):
        a,b=Page(object(),1),Page(object(),1)
        @scoped
        def run():
            drawings(a);drawings(b);drawings(a);self.assertEqual(a.calls,2)
        with patch.dict(os.environ,{'QC_CACHE_PAGES':'1'}):run()
    def test_disabled(self):
        p=Page(object(),1)
        @scoped
        def run():text(p,'words');text(p,'words')
        with patch.dict(os.environ,{'QC_CACHE_PAGES':'0'}):run()
        self.assertEqual(p.calls,2)
