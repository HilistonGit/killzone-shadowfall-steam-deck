from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from deck_ab_controls import check_wall_age


class WallAge(unittest.TestCase):
    def test_require_both_windows(self):
        env = dict(GOW3_RETAIN_TRIPLET_LEVEL='Section_Wall',GOW3_RETAIN_COMPACT_LEVEL='Section_Wall',
                   GOW3_TRACE_STAGING_MISSES='1',KZSF_COURTYARD_PROFILE='auto')
        before = 'Staging descent: frame=6600 size32=1 size64=0 ring=8 age=2900\n'
        after = before.replace('6600','8100')
        check_wall_age(env,before+after,True)
        check_wall_age(env,(before+after).replace('2900','1300'),False)
        for log in (before,after,before+after.replace('2900','1300')):
            with self.assertRaises(ValueError):
                check_wall_age(env,log,True)
        with self.assertRaises(ValueError):
            check_wall_age(dict(env,GOW3_RETAIN_DESCENT_LEVEL='Section_Wall'),before+after,True)
