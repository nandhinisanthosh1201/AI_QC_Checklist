import unittest
import numpy as np
import fitz
from fe_qc.vector import extract, masks, swing_evidence
from fe_qc.validation import validate

class TestVector(unittest.TestCase):
    def test_native_path_and_swing(self):
        doc=fitz.open(); p=doc.new_page(width=200,height=200)
        p.draw_rect(fitz.Rect(20,20,120,120)); p.draw_line((20,20),(120,70)); p.draw_line((120,70),(20,120)); p.insert_text((30,150),'ELEVATION')
        pix=p.get_pixmap(); text, seg=extract(p,pix,1)
        self.assertEqual(text[0].text,'ELEVATION')
        h,v=masks(seg,(200,200,3),(0,0,200,200)); self.assertTrue(h.any() and v.any())
        lab=np.zeros((200,200),np.int32); lab[20:121,20:121]=1
        c={'id':1,'kind':'CABINET','text':'','x0':20,'y0':20,'x1':120,'y1':120,'area_px':9801,'w_in':25,'h_in':25}
        swing_evidence(seg,{1:c},lab); self.assertTrue(c['vector_swing']); self.assertEqual(validate({1:c},True),[]); self.assertEqual(c['kind'],'CABINET')
        c['text']='DOOR BY OTHERS'; self.assertEqual(validate({1:c},True),[1]); self.assertEqual(c['kind'],'UNKNOWN')
    def test_material_alone(self):
        c={'id':1,'kind':'CABINET','text':'WD-A','x0':0,'y0':0,'x1':100,'y1':100,'area_px':9801,'w_in':25,'h_in':25}
        self.assertEqual(validate({1:c},True),[1])

if __name__=='__main__': unittest.main()
