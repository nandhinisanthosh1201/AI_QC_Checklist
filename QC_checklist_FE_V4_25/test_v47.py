import unittest
from fe_qc.general_v47 import reconcile_mixed, recover_simple, filter_dimensions, exclude_scope
from fe_qc.ocr import Text

def unit(i,x0,y0,x1,y1,kind='CABINET'):return dict(cabinet_id=i,x0=x0,y0=y0,x1=x1,y1=y1,kind=kind)
def run():return dict(cabinet_id='a',side='right',edge_x=100,y0=0,y1=100,eval=dict(expected_fe='REQUIRED',neighbor='OPEN',notes=[]),rows=[])
class General(unittest.TestCase):
 def test_mixed(self):
  r=run();reconcile_mixed([r],[unit('a',0,0,100,100),unit('b',101,0,200,100,'SINK_CASEWORK')],4);self.assertEqual(r['eval']['expected_fe'],'NOT_REQUIRED')
 def test_partial(self):
  r=run();reconcile_mixed([r],[unit('a',0,0,100,100),unit('b',101,0,200,50,'SINK_CASEWORK')],4);self.assertEqual(r['eval']['expected_fe'],'VERIFY')
 def test_union(self):
  r=run();reconcile_mixed([r],[unit('a',0,0,100,100),unit('b',101,0,200,50),unit('c',101,50,200,100)],4);self.assertEqual(r['eval']['expected_fe'],'NOT_REQUIRED')
 def test_open(self):
  r=run();reconcile_mixed([r],[unit('a',0,0,100,100)],4);self.assertEqual(r['eval']['expected_fe'],'REQUIRED')
 def test_door(self):
  c={1:dict(id=1,kind='CABINET',text='DOOR BY OTHERS')};self.assertEqual(exclude_scope(c),[1])
 def test_simple(self):
  c=dict(id=1,kind='UNKNOWN',text='20.24.05 PL-C',x0=0,y0=0,x1=100,y1=100,w_in=25,h_in=25,area_px=10000,reason='candidate'); self.assertEqual(recover_simple({1:c},[((20,20),(20,40),False,0,1)],4),[1])
 def test_dimensions(self):
  s=[((0,10),(100,10),False,0,.3),((-1,9),(1,11),False,0,.3),((99,9),(101,11),False,0,.3),((0,30),(100,30),False,0,1)]; out,n=filter_dimensions(s,[Text('25',1,48,4,52,8)],4);self.assertEqual(n,1);self.assertIn(s[-1],out)
if __name__=='__main__':unittest.main()
