import unittest
from bubble_qc import same_group
from callout_geometry import cutting_line
import pymupdf as pdf
class Tests(unittest.TestCase):
 def test_groups(self):
  for a,b,ok in [('PANTRY 211','PANTRY 111',False),('MEN RESTROOM','WOMEN RESTROOM',False),('LOBBY RECEPTION','RECEPTION',True),('WAITING 1000 & RECEPTION 1010','RECEPTION 1010',True),('CONFERENCE ROOM','BREAK ROOM',False)]:
   self.assertEqual(same_group(a,b)[0],ok)
 def test_cut(self):
  q=pdf.Rect(-10,-10,10,10); vertices=((0,-10),(0,10),(14,0))
  self.assertGreater(cutting_line([{'items':[('l',pdf.Point(0,10),pdf.Point(0,90))]}],q,vertices),0)
  self.assertEqual(cutting_line([{'items':[('l',pdf.Point(0,30),pdf.Point(0,90))]}],q,vertices),0)
