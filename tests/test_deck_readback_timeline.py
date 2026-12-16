from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from deck_readback_timeline import analyze


class Timings(unittest.TestCase):
    def run_sample(self, times, size=64):
        game = 'LatencyFrame ts_us=10000\nLatencyFrame ts_us=70000'
        errors = 'LatencyGuestCamera seq=1 ts_us=40000\nBenchReadbackHex'
        errors += ''.join(f' {v:016x}' for v in (*times,123,456,size,1,7))
        return analyze(game, errors, 7, 0, 0, 1)[0]

    def test_components(self):
        r = self.run_sample([11000,15000,16000,22000,27000,30000])
        self.assertEqual([r[k+'_ms'] for k in ['queue','finish','other_callback','wake','total']],
                         [4,6,6,3,19])
        self.assertEqual((r['phase'],r['frame_ms'],r['main']), ('before',60,True))

    def test_no_download_crosses_flip(self):
        r = self.run_sample([65000,71000,0,0,72000,73000],0)
        self.assertEqual((r['phase'],r['frame_ms'],r['finish_ms']), ('multi-frame',None,0))

    def test_invalid(self):
        with self.assertRaises(ValueError):
            self.run_sample([11000,15000,16000,28000,27000,30000])
