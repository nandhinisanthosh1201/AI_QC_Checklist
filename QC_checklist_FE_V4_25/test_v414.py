import unittest
from fe_qc.stack_v414 import recover

class StackRecoveryTests(unittest.TestCase):
    def fixture(self):
        ppi=10; floor=850
        def seg(a,b):return (a,b,False,0,1)
        segs=[seg((100,20),(100,810)),seg((400,20),(400,810))]
        segs += [seg((100,y),(400,y)) for y in (20,350,620,810)]
        segs += [seg((250,20),(200,80)),seg((100,185),(150,125)),seg((100,185),(150,245)),seg((200,290),(250,350))]
        cells={1:dict(id=1,kind='CABINET',x0=103,y0=353,x1=397,y1=617),2:dict(id=2,kind='CABINET',x0=103,y0=623,x1=247,y1=807)}
        units=[dict(cabinet_id='A',x0=103,y0=353,x1=397,y1=617),dict(cabinet_id='B',x0=103,y0=623,x1=247,y1=807)]
        runs=[dict(cabinet_id='A',side='right',edge_x=397,y0=353,y1=617,eval={'expected_fe':'REQUIRED'}),dict(cabinet_id='B',side='left',edge_x=103,y0=623,y1=807,eval={'expected_fe':'REQUIRED'})]
        return units,runs,cells,segs,ppi,floor
    def test_full_height_right(self):
        args=self.fixture(); result=recover(*args)
        self.assertEqual(len(result),1)
        self.assertEqual(len(args[0]),1)
        right=[r for r in args[1] if r['side']=='right']
        self.assertEqual(len(right),1)
        self.assertEqual((right[0]['y0'],right[0]['y1']),(20,810))
        self.assertEqual(right[0]['eval']['expected_fe'],'REQUIRED')
    def test_no_upper_swing_no_recovery(self):
        a,b,c,d,e,f=self.fixture();self.assertFalse(recover(a,b,c,d[:-4],e,f))
    def test_door_exclusion_preserved(self):
        a,b,c,d,e,f=self.fixture();c[3]=dict(id=3,kind='DOOR',door_screen=True,x0=100,y0=20,x1=400,y1=350)
        self.assertFalse(recover(a,b,c,d,e,f))
    def test_no_floor_level_no_recovery(self):
        a,b,c,d,e,f=self.fixture();self.assertFalse(recover(a,b,c,d,e,f+100))
