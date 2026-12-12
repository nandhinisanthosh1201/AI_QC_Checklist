import unittest
import numpy as np
from fe_qc.validation_v21 import validate, fragmented_swing
from fe_qc.end_v21 import assess, assign
from fe_qc.ocr import Text
from fe_qc.fe_detect import compare

def cell(text='',kind='CABINET'):
    return dict(id=1,kind=kind,text=text,reason='candidate',x0=10,y0=10,x1=110,y1=110,area_px=10000,w_in=25,h_in=25)

def end(x=100,neighbor='OPEN',expected='REQUIRED'):
    return dict(side='right',edge_x=x,y0=20,y1=119,rows=[(x,y,neighbor,None) for y in range(20,120)],eval=dict(neighbor=neighbor,expected_fe=expected,exposure='EXPOSED',notes=[]))

class TestV21(unittest.TestCase):
    def test_shelf_profiles(self):
        for tag in ['ADJ','FIXED','2 ADJ','FIXED SHELF']:
            c=cell(tag);self.assertEqual(validate({1:c},True,4),[]);self.assertEqual(c['kind'],'CABINET')
    def test_material_only(self):
        c=cell('PL-A');self.assertEqual(validate({1:c},True,4),[1]);self.assertEqual(c['kind'],'UNKNOWN')
    def test_exclusion(self):
        c=cell('DOOR BY OTHERS');c['vector_swing']=True
        self.assertEqual(validate({1:c},True,4),[1]);self.assertEqual(c['kind'],'UNKNOWN')
    def test_fragmented_swing(self):
        c=cell(); lab=np.zeros((150,150),np.int32);lab[10:111,10:111]=1
        seg=[]
        for a,b in [((10,10),(40,25)),((50,30),(80,45)),((90,50),(110,60)),((10,110),(40,95)),((50,90),(80,75)),((90,70),(110,60))]:seg.append((a,b,True,0,1))
        fragmented_swing(seg,{1:c},lab);self.assertTrue(c.get('vector_swing'));self.assertEqual(validate({1:c},True,4),[])
    def test_parallel_diagonals(self):
        c=cell();lab=np.zeros((150,150),np.int32);lab[10:111,10:111]=1
        fragmented_swing([((15,20),(100,65),False,0,1),((15,40),(100,85),False,0,1)],{1:c},lab)
        self.assertFalse(c.get('vector_swing',False));self.assertEqual(validate({1:c},True,4),[1])
    def test_local_unknown(self):
        r=end(neighbor='UNKNOWN',expected='VERIFY');assess(r,{},4,(0,0,300,300));self.assertEqual(r['eval']['expected_fe'],'VERIFY')
        good=end();assess(good,{},4,(0,0,300,300));self.assertEqual(good['eval']['expected_fe'],'REQUIRED')
    def test_wall_open_comparison(self):
        self.assertEqual(compare('REQUIRED',False)[0],'FAIL');self.assertEqual(compare('REQUIRED',True)[0],'PASS');self.assertEqual(compare('NOT_REQUIRED',False)[0],'PASS')
    def test_geometry_before_expectation(self):
        r1=end(100,'WALL','NOT_REQUIRED');r2=end(120);t=Text('FE',1,98,60,103,66)
        self.assertEqual(assign([t],[r1,r2],4),[]);self.assertEqual(r1['fe_tags'],[t]);self.assertEqual(r2['fe_tags'],[])
    def test_ambiguous_tag(self):
        a,b=end(100),end(103);t=Text('FE',1,99,60,104,66);self.assertEqual(assign([t],[a,b],4),[t]);self.assertTrue(a['ambiguous_fe'] and b['ambiguous_fe'])
    def test_crop_boundary(self):
        r=end(5);assess(r,{},4,(0,0,300,300));self.assertEqual(r['eval']['expected_fe'],'VERIFY')
if __name__=='__main__':unittest.main()
