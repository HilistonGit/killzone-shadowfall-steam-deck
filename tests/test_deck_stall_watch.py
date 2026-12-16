import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from deck_stall_watch import eligible


class Eligibility(unittest.TestCase):
    def test_isolated_arms(self):
        env = {'GOW3_BENCH_SURVIVAL':'1'}
        route = dict(requested_chapter=7,requested_checkpoint=4,settings={'lod_distance':'50'},
                     screenshots_s=[10,15,47,56])
        m = dict(route=route,overrides=env,interactive=False,profile='none',resolution='720p',
                 temperature_limit_c=80,build_sha256='build',status='starting')
        self.assertTrue(eligible(m,'build','1a'))
        self.assertFalse(eligible(m,'build','2b'))
        for k,v in [('interactive',True),('temperature_limit_c',81),('status','captured'),
                    ('build_sha256','other'),('resolution','800p')]:
            self.assertFalse(eligible({**m,k:v},'build','4a'))
        env.update(GOW3_BORROW32_LEVEL='Section_Maintenance',GOW3_RETAIN_TRIPLET_LEVEL='Section_Maintenance')
        self.assertTrue(eligible(m,'build','3b'))
        self.assertFalse(eligible(m,'build','1a'))
        route['screenshots_s'] = [10,15,29,34,39,56]
        self.assertFalse(eligible(m,'build','2b'))
