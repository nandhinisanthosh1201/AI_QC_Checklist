import unittest
from fe_qc.base_v415 import recover

class BaseRecoveryTests(unittest.TestCase):
    def fixture(self):
        def seg(a,b): return (a,b,False,0,1)
        segs=[seg((100,100),(100,380)),seg((280,100),(280,380))]
        segs += [seg((100,y),(280,y)) for y in (100,160,250,380)]
        segs += [seg((105,380),(105,420)),seg((280,380),(280,420)),seg((105,380),(280,380)),seg((105,420),(280,420))]
        units=[dict(cabinet_id='A',kind='CABINET',zone='BASE',x0=104,y0=163,x1=280,y1=247)]
        cells={1:dict(id=1,kind='CABINET',x0=104,y0=163,x1=276,y1=247)}
        runs=[dict(cabinet_id='A',side='left',eval=dict(neighbor='OPEN',expected_fe='REQUIRED',notes=[]))]
        return units,runs,cells,segs,10,420,(0,0,500,500)
    def test_complete_base(self):
        args=self.fixture(); out=recover(*args)
        self.assertEqual(out[0]['bbox_px'],[100,100,280,380]); self.assertEqual(args[1][0]['y1'],380)
    def test_no_kick_no_recovery(self):
        a,b,c,d,e,f,g=self.fixture(); self.assertFalse(recover(a,b,c,d[:-4],e,f,g))
    def test_door_protection(self):
        a,b,c,d,e,f,g=self.fixture(); c[2]=dict(id=2,kind='DOOR',door_screen=True,x0=100,y0=100,x1=280,y1=160); self.assertFalse(recover(a,b,c,d,e,f,g))
    def test_different_setback_not_forced(self):
        a,b,c,d,e,f,g=self.fixture(); d=[((p[0]+3 if p[0]==105 else p[0],p[1]),(q[0]+3 if q[0]==105 else q[0],q[1]),da,gr,w) for p,q,da,gr,w in d]; self.assertEqual(recover(a,b,c,d,e,f,g)[0]['bbox_px'][0],100)
