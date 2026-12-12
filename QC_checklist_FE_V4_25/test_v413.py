import unittest
from fe_qc.ocr import Text
from fe_qc.hardware_v413 import schedule_refs, screen

class HardwareDoorTests(unittest.TestCase):
    def fixture(self, desc='DOUBLE ACTING SPRING HINGE', tag='H-9.7', text='PL-C'):
        t=Text(tag,1,150,15,170,25)
        rows=schedule_refs([Text(tag,1,300,10,320,20),Text(desc,1,350,10,500,20)])
        c=dict(id=1,kind='CABINET',x0=20,y0=0,x1=100,y1=100,vector_swing=True,text=text)
        seg=[((140,20),(130,20),False,0,1),((130,20),(101,40),False,0,1)]
        return {1:c},[t],seg,4,rows
    def test_different_tag(self):
        args=self.fixture(); self.assertEqual(screen(*args)[0]['decision'],'EXCLUDED_DOOR')
        self.assertEqual(args[0][1]['kind'],'DOOR')
    def test_normal_hinge(self):
        self.assertFalse(screen(*self.fixture('SALICE SOFT CLOSE HINGE')))
    def test_disconnected_leader(self):
        a,b,c,d,e=self.fixture(); self.assertFalse(screen(a,b,c[:1],d,e))
    def test_shelf_protection(self):
        self.assertFalse(screen(*self.fixture(text='ADJ')))
    def test_schedule_not_callout(self):
        a,b,c,d,e=self.fixture(); self.assertFalse(screen(a,[Text('H-9.7',1,300,10,320,20)],c,d,e))
