import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_campaign_scenario import configure, selection
from deck_grounded_campaign import CARD_COUNTS


class Campaign(unittest.TestCase):
    def test_each_chapter_selects_its_own_index_and_checkpoint(self):
        self.assertEqual(CARD_COUNTS, (2, 3, 6, 4, 4, 4, 4, 5, 5, 1))
        for chapter, count in enumerate(CARD_COUNTS, 1):
            for point in range(1, count + 1):
                with self.subTest(chapter=chapter, point=point):
                    scenario = configure({}, chapter, point)
                    keys = [x['input'] for x in scenario['setup'] if 'input' in x]
                    nav = ['down'] * (chapter - 1)
                    if chapter == 9:
                        nav.extend(['down', 'up'])
                    self.assertEqual(keys, ['down', 'cross'] + nav +
                                     ['right'] * (point - 1) + ['cross', 'cross'])
                    self.assertTrue(scenario['require_chapter_unlock'])
                    self.assertTrue(scenario['require_world_camera'])
                    self.assertEqual(len(scenario['expected_asset_levels']), 1)
                    if chapter == 1:
                        self.assertEqual(scenario['expected_asset_levels'], ['prologue'])

    def test_invalid_index_is_rejected(self):
        for c, k in ((0, 1), (11, 1), (1, 0), (1, 33), (1, 3), (10, 2)):
            with self.assertRaises(ValueError):
                selection(c, k)


if __name__ == '__main__':
    unittest.main()
