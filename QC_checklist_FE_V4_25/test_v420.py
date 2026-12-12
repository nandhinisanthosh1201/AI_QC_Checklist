import unittest
from copy import deepcopy
from fe_qc.stack_v420 import recover


def fixture():
    cells={}
    for i in range(4):
        cells[i+1]=dict(id=i+1,kind='CABINET' if i<3 else 'UNKNOWN',text=f'PL-A 9.8.{i+1}',x0=30,y0=10+i*21,x1=60,y1=30+i*21,w_in=30,h_in=20,reason='fixture')
    cells[9]=dict(id=9,kind='WALL',text='',x0=20,x1=29,y0=0,y1=100,w_in=9,h_in=100)
    units=[dict(cabinet_id='A',kind='CABINET',x0=30,y0=10,x1=60,y1=51),dict(cabinet_id='B',kind='CABINET',x0=30,y0=52,x1=60,y1=93)]
    runs=[dict(cabinet_id='A',side='right',edge_x=60,eval=dict(neighbor='OPEN',expected_fe='REQUIRED'))]
    return units,runs,cells


class StackRecovery(unittest.TestCase):
    def test_four_distinct_units(self):
        u,r,c=fixture(); found=recover(u,r,c,1,97)
        self.assertEqual(len(found),4); self.assertEqual(len(u),4);self.assertEqual(len(r),8)
        self.assertTrue(all(s['eval']['expected_fe']=='NOT_REQUIRED' for s in r if s['side']=='left'))
        self.assertTrue(all(s['eval']['expected_fe']=='REQUIRED' for s in r if s['side']=='right'))
    def test_no_wall_no_recovery(self):
        u,r,c=fixture();del c[9];self.assertEqual(recover(u,r,c,1,97),[])
    def test_no_exposure_no_recovery(self):
        u,r,c=fixture();r[0]['eval']['neighbor']='UNKNOWN';self.assertEqual(recover(u,r,c,1,97),[])
    def test_no_component_ids_no_recovery(self):
        u,r,c=fixture()
        for v in c.values():v['text']='PL-A'
        self.assertEqual(recover(u,r,c,1,97),[])
    def test_discontinuous_column_no_recovery(self):
        u,r,c=fixture();c[2]['y0']+=5;self.assertEqual(recover(u,r,c,1,97),[])
    def test_fe_annotations_not_needed(self):
        u,r,c=fixture();u2,r2,c2=deepcopy((u,r,c))
        for v in c2.values():v['text']+=' FE'
        self.assertEqual(recover(u,r,c,1,97),recover(u2,r2,c2,1,97))

if __name__=='__main__': unittest.main()
