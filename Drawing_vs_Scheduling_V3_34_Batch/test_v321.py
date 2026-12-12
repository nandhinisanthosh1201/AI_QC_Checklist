import unittest
from bubble_qc import check_bubbles
class TestTargets(unittest.TestCase):
 def run_case(self,kind,target,missing=False):
  source=dict(id='1:1',view_id='1',type='PLAN',view_title='PLAN - PANTRY 211')
  dest=dict(id='2:1',view_id='2',type=target,view_title=target+' - CABINET')
  ref=dict(reference='2/B',target_sheet='B',target_view='9' if missing else '2',source_view='1:1',reference_origin='GRAPHICAL_BUBBLE',v319_kind=kind,v318_callout_geometry=True)
  data=dict(v318_geometry_verified=True,pages=[dict(page=1,sheet_id='A',page_role='DRAWING',views=[source],references=[ref]),dict(page=2,sheet_id='B',page_role='DRAWING',views=[dest],references=[])])
  result=check_bubbles(data)
  self.assertEqual(set(result['by_check']),{'CALLOUT_BUBBLE','SECTION_BUBBLE'})
  return result['findings'][0]
 def test_section_targets(self):
  for target in ('SECTION','PLAN_SECTION','DETAIL'):
   f=self.run_case('SECTION_BUBBLE',target);self.assertEqual(f['reference_status'],'MATCHED');self.assertEqual(f['status'],'REVIEW_REQUIRED');self.assertIsNone(f['group_evidence'])
 def test_wrong_targets(self):
  for kind,target in [('SECTION_BUBBLE','ELEVATION'),('CALLOUT_BUBBLE','DETAIL'),('CALLOUT_BUBBLE','SECTION')]:
   self.assertEqual(self.run_case(kind,target)['reason'],'TARGET_VIEW_TYPE_MISMATCH')
 def test_missing(self):
  self.assertEqual(self.run_case('SECTION_BUBBLE','DETAIL',True)['reason'],'TARGET_VIEW_NOT_FOUND')
