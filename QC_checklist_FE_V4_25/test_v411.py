import unittest
import numpy as np
from fe_qc.door_v411 import screen
from test_v48 import cell

class GateClassificationTests(unittest.TestCase):
    def fixture(self,text=''):
        c=cell(text); c.update(x0=200,x1=340)
        img=np.full((500,500,3),255,np.uint8)
        img[260:385,20:190:3]=0
        return c,img,[dict(y=402,x0=0,x1=450)]
    def test_gate_context(self):
        c,i,b=self.fixture(); r=screen({1:c},4,1000,b,i)
        self.assertEqual(r[0]['decision'],'EXCLUDED_GATE'); self.assertEqual(c['kind'],'DOOR')
    def test_no_context(self):
        c,i,b=self.fixture(); i[:]=255
        self.assertEqual(screen({1:c},4,1000,b,i)[0]['decision'],'DOOR_OR_CABINET_REVIEW'); self.assertEqual(c['kind'],'DOOR_CANDIDATE')
    def test_cabinet_protection(self):
        c,i,b=self.fixture('ADJ'); self.assertFalse(screen({1:c},4,1000,b,i)); self.assertEqual(c['kind'],'CABINET')
    def test_explicit_door(self):
        c,i,b=self.fixture('DOOR BY OTHERS'); self.assertEqual(screen({1:c},4,1000,b,i)[0]['decision'],'EXCLUDED_DOOR'); self.assertEqual(c['kind'],'DOOR')
