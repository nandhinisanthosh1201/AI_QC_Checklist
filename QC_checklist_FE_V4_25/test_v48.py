import unittest
from fe_qc.door_v48 import screen

def cell(text='',gap=0,h=38,w=35,swing=True):
    return dict(id=1,kind='CABINET',text=text,x0=0,x1=w*4,y0=400-gap*4-h*4,y1=400-gap*4,w_in=w,h_in=h,vector_swing=swing)
class DoorTests(unittest.TestCase):
    def check(self,c,expected):
        out=screen({1:c},4,400)
        self.assertEqual(out[0]['decision'] if out else None,expected)
        self.assertEqual(c['kind'],'UNKNOWN' if expected else 'CABINET')
    def test_explicit(self): self.check(cell('DOOR BY OTHERS',h=84),'EXCLUDED_DOOR')
    def test_gate(self): self.check(cell('PL-C H-7.4 H-7.3'),'DOOR_OR_CABINET_REVIEW')
    def test_hardware(self): self.check(cell('GATE LATCH'),'EXCLUDED_DOOR')
    def test_raised_base(self): self.check(cell('PL-C',gap=4),None)
    def test_tall_shelves(self): self.check(cell('ADJ FIXED',h=84),None)
    def test_id(self): self.check(cell('20.24.05 PL-C'),None)
    def test_upper_simple(self): self.check(cell('PL-C',gap=54,swing=False),None)
    def test_cabinet_door(self): self.check(cell('CABINET DOOR FRAME'),None)
if __name__=='__main__': unittest.main()
