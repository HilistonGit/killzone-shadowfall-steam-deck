import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_childhood import window


class Childhood(unittest.TestCase):
    def test_exclude_crossing_and_preserve_tail(self):
        frames = [(1.99, 500), (2.01, 520)] + [(2.01+i*.04, 40) for i in range(1, 24)]
        frames.append((3.0, 65))
        data = window(frames, 2, 3)
        self.assertEqual((data['fps'], data['peak'], data['over50']), (25, 65, 1))

    def test_reject_short_scene(self):
        with self.assertRaises(ValueError):
            window([(2.5, 40)], 2, 20)
