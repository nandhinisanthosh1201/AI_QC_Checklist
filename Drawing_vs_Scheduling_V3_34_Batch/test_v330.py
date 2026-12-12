import unittest
from bubble_qc import check_bubbles
class Rules(unittest.TestCase):
 def run_case(self,kind,role,title,name=None):
  d={'v318_geometry_verified':True,'pages':[{'page':1,'sheet_id':'1','page_role':'DRAWING','views':[{'id':'1:1','type':'ELEVATION'}],'references':[{'reference':'A/2','target_sheet':'2','target_view':'A','source_view':'1:1','reference_origin':'GRAPHICAL_BUBBLE','v319_kind':kind}]},{'page':2,'sheet_id':'2','views':[{'id':'2:1','view_id':'A','type':role,'view_title':title}],'v330_sheet_name':name}]}
  return check_bubbles(d)['findings'][0]['status']
 def test_section(self):
  for role,title in [('SECTION','SECTION'),('PLAN_SECTION','PLAN SECTION'),('PLAN_SECTION','PLAN SECTION WALL - ROOM 99')]:self.assertEqual(self.run_case('SECTION_BUBBLE',role,title),'PASS')
  self.assertEqual(self.run_case('SECTION_BUBBLE','ELEVATION','ELEVATION'),'FAIL')
 def test_detail(self):
  self.assertEqual(self.run_case('DETAIL_BUBBLE','PLAN','PLAN','ANY SHEET NAME'),'PASS')
  self.assertEqual(self.run_case('DETAIL_BUBBLE','PLAN','PLAN'),'REVIEW_REQUIRED')
if __name__=='__main__':unittest.main()
