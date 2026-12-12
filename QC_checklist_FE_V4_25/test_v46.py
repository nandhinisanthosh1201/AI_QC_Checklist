import unittest
from fe_qc.adjacency_v46 import reconcile_walls
from test_v44 import run
class WallTests(unittest.TestCase):
 def check(self, lines, expected):
  r=run('a',100,100,400,'left'); r['zone']='MID'
  seg=[((x,0),(x,450),False,0.,1) for x in lines]
  reconcile_walls([r],seg,[],10,450)
  self.assertEqual(r['eval']['expected_fe'],expected)
 def test_wall(self): self.check([90,50],'NOT_REQUIRED')
 def test_single_line(self): self.check([90],'REQUIRED')
 def test_open(self): self.check([50,10],'REQUIRED')
