import unittest
import test_v415
from fe_qc.base_v415 import recover
from fe_qc.toe_kick import check

class FloorRecoveryTests(unittest.TestCase):
    def test_inset_internal_divisions(self):
        a,b,c,d,e,f,g=test_v415.BaseRecoveryTests().fixture()
        d=[((p[0]+18,p[1]),(q[0]-18,q[1]),da,gr,w) if p[1]==q[1] and p[1] in (160,250) else (p,q,da,gr,w) for p,q,da,gr,w in d]
        self.assertEqual(recover(a,b,c,d,e,f,g)[0]['bbox_px'],[100,100,280,380])
    def test_mid_zone_floor_mounted(self):
        def seg(a,b): return (a,b,False,0,1)
        s=[seg((100,100),(100,380)),seg((280,100),(280,380)),seg((105,380),(105,420)),seg((275,380),(275,420)),seg((105,380),(275,380)),seg((105,420),(275,420))]
        e=dict(detail=dict(floor_y_px=420,scale_px_per_in=10,scale_source='dimension_text'),cabinets=[dict(kind='CABINET',zone='MID',cabinet_id='A',bbox_px=[100,100,280,380])],side_checks=[dict(cabinet_face='left',cabinet_id='A',edge_x_px=100,neighbor='OPEN',expected_fe='REQUIRED',actual_fe=True,status='PASS',side_id='S1'),dict(cabinet_face='right',cabinet_id='A',edge_x_px=280,neighbor='WALL',expected_fe='NOT_REQUIRED',actual_fe=False,status='PASS',side_id='S2')])
        rows,_=check(e,s,(0,0,500,500)); self.assertEqual(len(rows),1); self.assertEqual(rows[0]['status'],'PASS')
