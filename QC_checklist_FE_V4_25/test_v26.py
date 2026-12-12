import unittest
from fe_qc.validation_v26 import recover_drawers
from fe_qc.report import markup
import numpy as np, tempfile, os

class DrawerTests(unittest.TestCase):
    def fixture(self):
        cells={}; seg=[]
        for i,(y,h) in enumerate([(10,40),(55,40),(100,140)],1):
            cells[i]=dict(id=i,kind='UNKNOWN',reason='unknown',text='',x0=20,x1=199,y0=y,y1=y+h-1,w_in=18,h_in=h/10,area_px=180*h)
            seg.extend([((85,y+12),(135,y+12),False,0,1),((85,y+16),(135,y+16),False,0,1)])
        return cells,seg
    def test_recovery(self):
        c,s=self.fixture(); self.assertEqual(recover_drawers(c,s,10,280),[1,2,3]); self.assertTrue(all(x['kind']=='CABINET' for x in c.values()))
    def test_no_pull(self):
        c,s=self.fixture(); self.assertEqual(recover_drawers(c,s[:4],10,280),[])
    def test_equipment_exclusion(self):
        c,s=self.fixture(); c[3]['kind']='EQUIPMENT_REMOVABLE'; self.assertEqual(recover_drawers(c,s,10,280),[])
    def test_no_checks_markup(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d, patch('fe_qc.report.cv2.putText', wraps=__import__('cv2').putText) as p:
            markup(np.full((200,400,3),255,np.uint8),[],os.path.join(d,'out.png'))
            self.assertTrue(any(call.args[1] == 'RESULT: REVIEW' for call in p.call_args_list))
if __name__=='__main__': unittest.main()
