import unittest
import numpy as np
from fe_qc.end_v22 import neighbor,evaluate
class TestV22(unittest.TestCase):
    def test_unknown_geometry(self):
        lab=np.array([[1,0,2,2,2,2]])
        for kind in ('OUTSIDE','WALL','PANEL','OPEN'):
            cells={1:{'kind':'CABINET'},2:{'kind':kind,'text':''}}
            self.assertEqual(neighbor(lab,cells,1,0,0,1,4,[]),('UNKNOWN',2))
    def test_labelled_wall_and_open(self):
        lab=np.array([[1,0,2,2,2]])
        for kind,text,expected in [('WALL','SIDE WALL','WALL'),('OPEN','WALL FINISH BY OTHERS','OPEN'),('WALL','WALL FINISH','UNKNOWN'),('PANEL','FINISHED PANEL','PANEL')]:
            self.assertEqual(neighbor(lab,{1:{'kind':'CABINET'},2:{'kind':kind,'text':text}},1,0,0,1,4,[])[0],expected)
    def check(self,kinds):
        return evaluate({'rows':[(10,y,k,None) for y,k in enumerate(kinds)],'side':'right','y0':0,'y1':len(kinds)-1},{},1,100)
    def test_contiguous(self):
        self.assertEqual(self.check(['OPEN']*4+['UNKNOWN']*2)['expected_fe'],'REQUIRED')
        self.assertEqual(self.check(['OPEN']*2+['WALL']*3+['OPEN']*2)['expected_fe'],'VERIFY')
    def test_concealed(self):
        self.assertEqual(self.check(['WALL']*8)['expected_fe'],'NOT_REQUIRED')
        self.assertEqual(self.check(['DEPTH']*8)['expected_fe'],'VERIFY')
if __name__=='__main__': unittest.main()
