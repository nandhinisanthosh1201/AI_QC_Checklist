import unittest
from fe_qc.continuity_v44 import reconcile, share_continuous

def unit(i,x0,x1,y0,y1): return dict(cabinet_id=i,x0=x0,x1=x1,y0=y0,y1=y1)
def run(i,x,a,b,side='right',tags=()): return dict(cabinet_id=i,edge_x=x,y0=a,y1=b,side=side,rows=[],fe_tags=list(tags),eval=dict(expected_fe='REQUIRED',neighbor='OPEN',notes=[]))
class Tests(unittest.TestCase):
 def test51_shared_base(self):
  a,b=run('a',100,0,100),run('b',100,0,100,'left'); reconcile([a,b],[unit('a',0,100,0,100),unit('b',100,200,0,100)],10); self.assertEqual([r['eval']['expected_fe'] for r in (a,b)],['NOT_REQUIRED']*2)
 def test52_adjacent_upper(self):
  a=run('a',100,20,100,'left'); reconcile([a],[unit('a',100,200,20,100),unit('b',0,96,0,110)],10); self.assertEqual(a['eval']['expected_fe'],'NOT_REQUIRED')
 def test_partial_exposure(self):
  a=run('a',100,0,100); reconcile([a],[unit('a',0,100,0,100),unit('b',100,200,50,100)],10); self.assertEqual(a['eval']['expected_fe'],'REQUIRED')
 def test53_stack(self):
  a,b=run('a',100,0,100,tags=['FE']),run('b',100,100,200); share_continuous([a,b],[unit('a',0,100,0,100),unit('b',0,100,100,200)],[((100,0),(100,200),False,0.0,1)],10); self.assertEqual(b['fe_tags'],['FE'])
 def test_separate_stack(self):
  a,b=run('a',100,0,100,tags=['FE']),run('b',100,100,200); share_continuous([a,b],[],[],10); self.assertFalse(b['fe_tags'])
if __name__=='__main__': unittest.main()
