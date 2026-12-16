from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from deck_steering_response import turns, pair


class Steering(unittest.TestCase):
    def test_partial(self):
        log = ''.join(f'LatencyInput seq={i} ts_us={t} buttons=0 lx=128 ly=128 rx={rx} ry=128\n'
                      for i,(t,rx) in enumerate([(120000,128),(155000,194),(167000,194)]))
        for i in range(8):
            yaw = 0 if i<5 else -.05
            log += f'LatencyGuestCamera seq={i} ts_us={10000+30000*i} view=ab matrix=1,{yaw},0,0,0,1,0,0,0,0,1,0,0,0,0,1\n'
        rows = turns(log,0,0,1)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['rx'],194)
        self.assertEqual(rows[0]['motion']['one_degree_ms'],5)
        self.assertEqual(turns(log.replace('rx=194','rx=130'),0,0,1),[])
        self.assertIsNone(turns(log.replace('seq=3 ts_us=100000','seq=8 ts_us=100000'),0,0,1)[0]['motion'])

    def test_pairs(self):
        a = dict(at_s=12,rx=194,motion=dict(one_degree_ms=15))
        b = dict(at_s=12.1,rx=194,motion=dict(one_degree_ms=25))
        self.assertEqual(pair([a],[b])['median_ms'],10)
        for group in ([b,b],[dict(b,rx=190)],[dict(b,motion=None)],[dict(b,at_s=13)]):
            self.assertIsNone(pair([a],group)['median_ms'])
        self.assertIsNone(pair([a,a],[b])['median_ms'])
