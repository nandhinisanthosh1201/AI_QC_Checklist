import unittest
from section_validation import evaluate,case_id
class TestSection(unittest.TestCase):
 def test_states(self):
  r={'reference':'A/B','bbox':[1,2,3,4],'source_view':'1:1'}; t={'id':'2:1'}; key=case_id(1,r,t)
  for c,d,expected in [('PASS','PASS','PASS'),('PASS','FAIL','FAIL'),('FAIL','PASS','FAIL'),('PASS','REVIEW_REQUIRED','REVIEW_REQUIRED')]:
   audit={'section_evidence':{key:{'component':{'status':c,'evidence':'test'},'direction':{'status':d,'evidence':'test'}}}}
   self.assertEqual(evaluate(1,r,t,audit)[0],expected)
  self.assertEqual(evaluate(1,r,t,{})[0],'REVIEW_REQUIRED')
  self.assertEqual(evaluate(2,r,t,audit)[0],'REVIEW_REQUIRED')
