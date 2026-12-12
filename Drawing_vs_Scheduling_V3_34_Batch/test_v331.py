import unittest
from bubble_qc import same_group
class RoomIdentifiers(unittest.TestCase):
 def test_prefixed(self):
  self.assertEqual(same_group('PLAN - NURSING C142','ELEVATION - NURSING C412')[1],'ROOM_NUMBER_MISMATCH')
 def test_same(self):
  self.assertTrue(same_group('PLAN SECTION BASE - TOILET C122','ELEVATION EAST - TOILET C122')[0])
 def test_numeric(self):
  self.assertEqual(same_group('PLAN - ROOM 3219','ELEVATION - ROOM 3239')[1],'ROOM_NUMBER_MISMATCH')
 def test_name(self):
  self.assertEqual(same_group('PLAN - HDFE EXTERIOR','ELEVATION - HDPE EXTERIOR')[1],'TITLE_GROUP_MISMATCH')
if __name__=='__main__': unittest.main()
