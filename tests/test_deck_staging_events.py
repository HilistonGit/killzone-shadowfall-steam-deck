import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_staging_events import bracket


class StagingMarkers(unittest.TestCase):
    def test_bounds(self):
        a, b = 'StreamBacking: 128 KiB cumulative', 'Maintenance borrow: frame=1'
        rows = [a, 'LatencyFrame ts_us=2000000', b, a, 'LatencyFrame ts_us=3000000', b]
        self.assertEqual(list(bracket(rows, 1)), [(None, 1, a), (1, 2, b), (1, 2, a), (2, None, b)])

    def test_reversed(self):
        with self.assertRaises(ValueError):
            list(bracket(['LatencyFrame ts_us=3', 'LatencyFrame ts_us=2'], 0))

