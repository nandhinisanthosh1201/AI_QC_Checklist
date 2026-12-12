import unittest
from fe_qc.door_v48 import screen
from test_v48 import cell
class LocalDoorTests(unittest.TestCase):
    def test_wrong_sheet_floor(self):
        c=cell(); r=screen({1:c},4,1000,[dict(y=402,x0=-100,x1=250)])
        self.assertEqual(r[0]['decision'],'DOOR_OR_CABINET_REVIEW')
        self.assertEqual(c['kind'],'UNKNOWN')
    def test_own_bottom_not_floor(self):
        c=cell(); self.assertFalse(screen({1:c},4,1000,[dict(y=400,x0=0,x1=140)]))
    def test_local_shelf_cabinet(self):
        c=cell('ADJ'); self.assertFalse(screen({1:c},4,1000,[dict(y=402,x0=-100,x1=250)]))
    def test_local_raised_cabinet(self):
        c=cell(gap=4); self.assertFalse(screen({1:c},4,1000,[dict(y=400,x0=-100,x1=250)]))
if __name__=='__main__': unittest.main()
