import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from deck_post_camera_cpu import samples,join


class MainSamples(unittest.TestCase):
    def test_bounds_and_pid(self):
        text=''.join(f' gow3-probe  222 10.{t:06d}:   1234 [unknown] (/usr/lib/libc.so.6)\n'
                     for t in (0,1000,2000,3000,4000,21000))
        rows=samples(text,222)
        r=join([(10001000,10004000,33000),(10004000,10021000,55000)],rows,10000000)
        self.assertEqual(r['normal']['samples'],3)
        self.assertEqual(r['long']['samples'],1)
        self.assertEqual(r['long']['pages'],[('0x1000',1)])
        with self.assertRaises(ValueError):
            samples(text,223)
        with self.assertRaises(ValueError):
            join([(0,1000,33000)],rows,0)

