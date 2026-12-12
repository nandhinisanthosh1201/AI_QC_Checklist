import unittest
from fe_qc.wall_v418 import reconcile

class WallChainTests(unittest.TestCase):
    def case(self, side='left', gap=10, partial=False, wall=True, conflict=False):
        r=dict(cabinet_id='C',side=side,edge_x=100,y0=0,y1=800,depth_conflict=conflict,eval=dict(neighbor='OPEN',expected_fe='REQUIRED'))
        def cell(i,kind,a,b,top=0):
            x0,x1=sorted((100+a*(1 if side=='right' else -1),100+b*(1 if side=='right' else -1)))
            return dict(id=i,kind=kind,x0=x0,x1=x1,y0=top,y1=800)
        cells={1:cell(1,'PANEL',gap,gap+20)}
        if wall: cells[2]=cell(2,'WALL',gap+21,gap+60,400 if partial else 0)
        reconcile([r],cells,10)
        return r['eval']['expected_fe']
    def test_left(self): self.assertEqual(self.case(),'NOT_REQUIRED')
    def test_right(self): self.assertEqual(self.case(side='right'),'NOT_REQUIRED')
    def test_open_gap(self): self.assertEqual(self.case(gap=40),'REQUIRED')
    def test_partial_wall(self): self.assertEqual(self.case(partial=True),'REQUIRED')
    def test_no_wall(self): self.assertEqual(self.case(wall=False),'REQUIRED')
    def test_depth_conflict(self): self.assertEqual(self.case(conflict=True),'REQUIRED')
