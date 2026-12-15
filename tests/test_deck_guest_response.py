import math
from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_guest_response import response, guest_samples


class GuestResponse(unittest.TestCase):
    def test_signed_wrap_and_second_update(self):
        for rx, sign in ((0, 1), (255, -1)):
            log = ''
            for i, angle in enumerate([179]*5 + [179.06, -177, -173]):
                a = math.radians(sign*angle)
                matrix = f'{math.cos(a)},{math.sin(a)}' + ',0'*14
                log += f'LatencyGuestCamera seq={i} ts_us={i*33000} view=ab matrix={matrix}\n'
            samples = guest_samples(log)
            result = response(samples, 163000, rx)
            self.assertAlmostEqual(result['first_turn_deg'], .06)
            self.assertEqual(result['one_degree_ms'], 35)
            self.assertIsNone(response(samples, 163000, 255-rx)['one_degree_ms'])
            self.assertIsNone(response(samples[:-1], 163000, rx))
            self.assertIsNone(response(guest_samples(log.replace('seq=5', 'seq=9')), 163000, rx))
            self.assertIsNone(response(guest_samples(log.replace('view=ab', 'view=cd', 2)), 163000, rx))
