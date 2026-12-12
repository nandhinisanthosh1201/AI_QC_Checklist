import unittest
from test_v420 import fixture
from fe_qc.stack_v420 import recover
from fe_qc.recovery_v421 import recover_faces
class Generalization(unittest.TestCase):
    def test_mirror(self):
        u,r,c=fixture()
        for q in u+list(c.values()):q['x0'],q['x1']=100-q['x1'],100-q['x0']
        r[0].update(side='left',edge_x=40)
        self.assertEqual(len(recover(u,r,c,1,97)),4)
        self.assertTrue(all(q['eval']['neighbor']=='WALL' for q in r if q['side']=='right'))
    def test_without_ids_confirmed_faces(self):
        u,r,c=fixture()
        for i in range(1,5):c[i].update(kind='CABINET',text='PL-A')
        self.assertEqual(len(recover(u,r,c,1,97)),4)
    def test_simple_face_without_id(self):
        _,_,c=fixture();c[4]['text']='PL-A'
        self.assertEqual(recover_faces(c,[((40,77),(40,82),False,0,1)],1),[4])
    def test_exclusion(self):
        _,_,c=fixture();c[4]['text']='PL-A DOOR BY OTHERS'
        self.assertEqual(recover_faces(c,[((40,77),(40,82),False,0,1)],1),[])
