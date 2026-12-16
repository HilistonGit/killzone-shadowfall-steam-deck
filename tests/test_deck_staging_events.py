import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_staging_events import bracket


class StagingMarkers(unittest.TestCase):
    def test_wall_device_requests(self):
        from deck_staging_events import device_bursts
        def event(kind, size, t=0, inside=True):
            return dict(event=f'Staging {kind} miss: frame=8358 type={t} request={size} recording=2',
                        contained=inside)
        events = [event('ring',11187200)]*3 + [event('dedicated',22374400)]*2
        events += [event('ring',5597184,1),event('ring',5597184,inside=False)]
        self.assertEqual(device_bursts(events),{8358:dict(ring=3,dedicated=2,capacity_bytes=96<<20)})
        with self.assertRaises(ValueError):
            device_bursts([event('ring',22374400)])

    def test_bounds(self):
        a, b = 'StreamBacking: 128 KiB cumulative', 'Maintenance borrow: frame=1'
        rows = [a, 'LatencyFrame ts_us=2000000', b, a, 'LatencyFrame ts_us=3000000', b]
        self.assertEqual(list(bracket(rows, 1)), [(None, 1, a), (1, 2, b), (1, 2, a), (2, None, b)])

    def test_reversed(self):
        with self.assertRaises(ValueError):
            list(bracket(['LatencyFrame ts_us=3', 'LatencyFrame ts_us=2'], 0))

