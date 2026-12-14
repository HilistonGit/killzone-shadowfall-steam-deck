import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from deck_campaign_scenario import configure,selection
class Campaign(unittest.TestCase):
 def test_each_chapter_selects_its_own_index_and_checkpoint(self):
  for chapter in range(1,11):
   s=configure({},chapter,3);keys=[x.get('input') for x in s['setup']]
   self.assertEqual(keys.count('down'),chapter)
   self.assertEqual(keys.count('right'),2)
   self.assertEqual(keys.count('cross'),3)
   self.assertTrue(s['require_chapter_unlock']);self.assertTrue(s['require_world_camera'])
   self.assertEqual(len(s['expected_asset_levels']),1)
   if chapter==1:self.assertEqual(s['expected_asset_levels'],['prologue'])
 def test_invalid_index_is_rejected(self):
  for c,k in ((0,1),(11,1),(1,0),(1,33)):
   with self.assertRaises(ValueError):selection(c,k)
if __name__=='__main__':unittest.main()
