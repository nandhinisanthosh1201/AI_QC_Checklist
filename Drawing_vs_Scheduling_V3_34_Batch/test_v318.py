import unittest
import pymupdf as pdf
from callout_geometry import circle,triangle
class GeometryTests(unittest.TestCase):
    def test_pointer(self):
        for angle in (0,90,180,270,45):
            import math
            a=math.radians(angle)
            def pt(x,y):return pdf.Point(x*math.cos(a)-y*math.sin(a),x*math.sin(a)+y*math.cos(a))
            p=[pt(-14,0),pt(14,0),pt(0,-14)]
            path={'fill':(0,0,0),'fill_opacity':1,'items':[('l',p[i],p[(i+1)%3]) for i in range(3)]}
            self.assertTrue(triangle(path,(0,0),20))
            path['fill']=None;self.assertFalse(triangle(path,(0,0),20))
    def test_circle(self):
        import math
        p=[pdf.Point(10*math.cos(i*math.pi/8),10*math.sin(i*math.pi/8)) for i in range(16)]
        q=pdf.Rect(-10,-10,10,10)
        self.assertTrue(circle({'rect':q,'items':[('l',p[i],p[(i+1)%16]) for i in range(16)]},q))
if __name__=='__main__':unittest.main()
