import unittest
from types import SimpleNamespace as T
from fe_qc.general_v49 import recover_stacked,recover_vanities,preserve_partial

class V49(unittest.TestCase):
    def cell(self,kind='UNKNOWN',text='20.24.05 PL-C',y0=0,y1=240):
        return dict(id=1,kind=kind,text=text,x0=0,y0=y0,x1=300,y1=y1,w_in=30,h_in=(y1-y0)/10,area_px=300*(y1-y0),reason='unknown')
    def test_stacked(self):
        c=self.cell(); s=self.cell('CABINET',y0=240,y1=540);s['id']=2
        self.assertEqual(recover_stacked({1:c,2:s},[((150,30),(150,140),False,.5,1)],10),[1])
    def test_no_pull(self):
        c=self.cell();s=self.cell('CABINET',y0=240,y1=540);s['id']=2
        self.assertEqual(recover_stacked({1:c,2:s},[],10),[])
    def test_vanity(self):
        c=self.cell(text='SINK',y0=100,y1=270); u=[];r=[]
        ts=[T(text=t,cx=150,cy=y) for t,y in [('SINK',150),('H-4.1.1',200),('OPEN',290),('TO WALL',310)]]
        self.assertEqual(recover_vanities(u,r,{1:c},ts,[],10,400),[1]);self.assertEqual(len(r),2)
    def test_no_open_below(self):
        c=self.cell(text='SINK',y0=100,y1=270)
        self.assertEqual(recover_vanities([],[],{1:c},[T(text='SINK',cx=150,cy=150)],[],10,400),[])
    def test_partial(self):
        r=dict(cabinet_id='C',side='left',edge_x=300,y0=0,y1=300,rows=[(300,y,'OPEN',None) for y in range(200,301)],eval=dict(notes=['V4.7 partial shared boundary'],expected_fe='VERIFY'))
        preserve_partial([r],[dict(cabinet_id='V',kind='SINK_CASEWORK',x0=0,x1=300,y0=0,y1=180)],10)
        self.assertEqual(r['eval']['expected_fe'],'REQUIRED')
    def test_partial_unknown(self):
        r=dict(cabinet_id='C',side='left',edge_x=300,y0=0,y1=300,rows=[(300,y,'UNKNOWN',None) for y in range(200,301)],eval=dict(notes=['V4.7 partial shared boundary'],expected_fe='VERIFY'))
        preserve_partial([r],[],10);self.assertEqual(r['eval']['expected_fe'],'VERIFY')
