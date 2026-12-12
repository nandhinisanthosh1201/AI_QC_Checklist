import unittest
from fe_qc.end_v25 import equipment_leaders, floating_walls
from fe_qc.end_v21 import assign
from fe_qc.ocr import Text

class V25(unittest.TestCase):
    def test_equipment_leader(self):
        c=dict(id=1,kind='CABINET',x0=100,x1=340,y0=100,y1=400,w_in=24,h_in=30)
        t=Text('REF-2 BY OTHERS',1,40,30,160,50)
        seg=[((170,40),(200,40),False,0,1),((200,40),(220,100),False,0,1)]
        self.assertEqual(equipment_leaders({1:c},[t],seg,10,400),[1]); self.assertEqual(c['kind'],'EQUIPMENT_REMOVABLE')
    def test_no_leader_no_reclassification(self):
        c=dict(id=1,kind='CABINET',x0=100,x1=340,y0=100,y1=400,w_in=24,h_in=30)
        self.assertEqual(equipment_leaders({1:c},[Text('REF-2 BY OTHERS',1,40,30,160,50)],[],10,400),[])
    def test_floating_wall_not_confirmed(self):
        c=dict(id=1,kind='WALL',text='',x0=0,x1=50,y0=0,y1=500,w_in=5,h_in=50)
        r=dict(side='left',edge_x=60,y0=100,y1=300,rows=[(60,y,'OPEN',2) for y in range(100,301)])
        floating_walls([r],{1:c},10,500); self.assertTrue(r['wall_candidate']['floating']); self.assertEqual({x[2] for x in r['rows']},{'UNKNOWN'})
    def test_panel_face_direction(self):
        r=[dict(side='left',edge_x=100,y0=0,y1=100,enclosure=True),dict(side='right',edge_x=105,y0=0,y1=100,enclosure=True)]
        self.assertEqual(assign([Text('FE',1,87,40,97,50),Text('FE',1,108,40,118,50)],r,10),[]); self.assertEqual([len(x['fe_tags']) for x in r],[1,1])
