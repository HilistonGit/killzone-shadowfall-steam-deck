import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_grounded_campaign import priority_plan, survey_due, PRIORITY


class Survey(unittest.TestCase):
    def test_gate(self):
        self.assertFalse(survey_due(14400, 1, False))
        self.assertFalse(survey_due(60000, 1, True))
        self.assertTrue(survey_due(14401, 1, False))

    def test_batch(self):
        routes, plan = priority_plan('suite', 'build', 'seed', '/bench')
        self.assertEqual(len(routes), len(PRIORITY))
        for card, run in zip(PRIORITY, plan['runs'], strict=True):
            self.assertEqual(run['name'], 'suite-' + card.replace('-', ''))
            self.assertIn(run['scenario'], routes)
            self.assertEqual(run['max_temp'], 80)
            self.assertEqual(run['env']['GOW3_BENCH_SURVIVAL'], '1')
            self.assertEqual(run['env']['KZSF_COURTYARD_PROFILE'], 'auto')
            self.assertNotIn('GOW3_DIRECT_COPY_LEVEL', run['env'])
            self.assertNotIn('GOW3_STAGING_RESERVE_LAYOUT', run['env'])
            self.assertEqual(run['cache_seed'], 'seed')
