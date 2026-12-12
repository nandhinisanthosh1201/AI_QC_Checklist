import unittest
from fe_qc.row_v422 import reconcile_panels

class PanelAdjacency(unittest.TestCase):
    def test_both_internal_faces_concealed(self):
        units=[dict(cabinet_id='C',x0=10,x1=100,y0=0,y1=100),dict(cabinet_id='L',kind='PANEL',x0=0,x1=10,y0=0,y1=100),dict(cabinet_id='R',kind='PANEL',x0=100,x1=110,y0=0,y1=100)]
        runs=[dict(cabinet_id=i,side=s,edge_x=x,y0=0,y1=100,eval=dict(expected_fe='REQUIRED',notes=[])) for i,s,x in [('L','right',10),('R','left',100),('R','right',110)]]
        self.assertEqual(len(reconcile_panels(units,runs,10)),2)
        self.assertEqual([r['eval']['expected_fe'] for r in runs],['NOT_REQUIRED','NOT_REQUIRED','REQUIRED'])
    def test_partial_coverage_not_suppressed(self):
        units=[dict(cabinet_id='C',x0=10,x1=100,y0=0,y1=50),dict(cabinet_id='L',kind='PANEL',x0=0,x1=10,y0=0,y1=100)]
        runs=[dict(cabinet_id='L',side='right',edge_x=10,y0=0,y1=100,eval=dict(expected_fe='REQUIRED',notes=[]))]
        self.assertEqual(reconcile_panels(units,runs,10),[])
        self.assertEqual(runs[0]['eval']['expected_fe'],'REQUIRED')
