import unittest, math
import pymupdf as pdf
from callout_geometry import cutting_line
class TestEdge(unittest.TestCase):
 def test_rotations(self):
  for angle in (0,45,90,180,270):
   t=math.radians(angle)
   def r(x,y):return (x*math.cos(t)-y*math.sin(t),x*math.sin(t)+y*math.cos(t))
   v=(r(0,-14),r(0,14),r(14,0));q=pdf.Rect(-10,-10,10,10)
   def path(a,b):return {'items':[('l',pdf.Point(*r(*a)),pdf.Point(*r(*b)))]}
   self.assertGreater(cutting_line([path((0,14),(0,40)),path((0,40),(0,80))],q,v),0)
   self.assertEqual(cutting_line([path((3,14),(3,80))],q,v),0)
   self.assertEqual(cutting_line([path((0,18),(0,80))],q,v),0)
   self.assertEqual(cutting_line([path((0,14),(80,14))],q,v),0)
if __name__=='__main__':unittest.main()
