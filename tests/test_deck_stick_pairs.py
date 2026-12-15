import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_compare_stick_pulses import compare


class StickPairs(unittest.TestCase):
    def test_compare_only_common_present_links_after_release(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp:
            a, b = [Path(tmp) / s for s in ('a', 'b')]
            route = dict(requested_chapter=8, requested_checkpoint=3,
                         capture=[dict(input='rx=255', at_s=t) for t in (53, 55)])
            manifest = dict(status='captured', build_sha256='build', resolution='720p',
                            duration_s=60, cache_state='seeded', settings_sha256='settings',
                            route=route, overrides=dict(GOW3_BENCH_FLIGHT='14,36,0,0,0,0,0'))
            for folder in (a, b):
                folder.mkdir()
                (folder / 'manifest.json').write_text(json.dumps(manifest))
                (folder / 'capture-errors.log').write_text(
                    'BenchFlight finished elapsed=50.02; native camera restored')
                pulses = [dict(rx=255, camera_response_ms=30, response_in_commanded_direction=True,
                               completion_after_ms=33, completion_observed_ms=t) for t in (65, 110)]
                if folder == b:
                    pulses[1]['rejected'] = 'ambiguous'
                (folder / 'input-camera-latency-review.json').write_text(json.dumps(dict(pulses=pulses)))
            result = compare(a, b)
            self.assertEqual(result['paired'], 2)
            self.assertEqual(result['paired_presents'], 1)
            self.assertEqual(result['completion_observed_ms']['control'], 65)
            (b / 'capture-errors.log').write_text(
                'BenchFlight finished elapsed=52.8; native camera restored')
            with self.assertRaisesRegex(ValueError, 'settled'):
                compare(a, b)
