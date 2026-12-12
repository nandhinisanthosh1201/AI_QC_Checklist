import unittest
from fe_qc.validation_v23 import validate,reconcile_internal_sampling

def cell(i,x,seed=False,diag=True,text=''):
    return dict(id=i,kind='CABINET',text=text,reason='candidate',x0=x,x1=x+60,y0=10,y1=130,area_px=7200,w_in=15,h_in=30,vector_swing=seed,diag_pos=45 if diag else 0,diag_neg=45 if diag else 0,diag_len=90 if diag else 0)
class TestV23(unittest.TestCase):
    def test_two_hop(self):
        c={i:cell(i,10+(i-1)*62,i==1) for i in range(1,5)}; self.assertEqual(validate(c,True,4),[4]);self.assertEqual(c[3]['kind'],'CABINET')
    def test_blank_and_excluded(self):
        c={1:cell(1,10,True),2:cell(2,72,diag=False),3:cell(3,72,text='DOOR BY OTHERS')}; self.assertEqual(set(validate(c,True,4)),{2,3})
    def test_misaligned(self):
        c={1:cell(1,10,True),2:cell(2,72)};c[2]['y0']+=12;self.assertEqual(validate(c,True,4),[2])
    def test_reciprocal_gap(self):
        u=[dict(cabinet_id='A',cells=[1]),dict(cabinet_id='B',cells=[2])];a=dict(cabinet_id='A',side='right',zone='BASE',edge_x=70,y0=0,y1=99,rows=[(70,y,'UNKNOWN' if y==0 else 'CABINET',None if y==0 else 2) for y in range(100)]);b=dict(cabinet_id='B',side='left',zone='BASE',edge_x=70,y0=0,y1=99,rows=[(70,y,'CABINET',1) for y in range(100)]);reconcile_internal_sampling([a,b],u,4);self.assertEqual(a['rows'][0][2],'CABINET');a['rows'][0]=(70,0,'OPEN',None);reconcile_internal_sampling([a,b],u,4);self.assertEqual(a['rows'][0][2],'OPEN')
if __name__=='__main__':unittest.main()
