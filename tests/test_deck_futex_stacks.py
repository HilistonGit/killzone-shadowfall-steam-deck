from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_futex_stacks import analyze


class Samples(unittest.TestCase):
    game = 'LatencyFrame ts_us=1000000\nLatencyFrame ts_us=1060000\nLatencyFrame ts_us=1093000'
    errors = 'LatencyGuestCamera seq=1 ts_us=1025000\nLatencyGuestCamera seq=2 ts_us=1062000\n'
    row = '  tid=000000000000000a rip=0000000000402000 image-relative=0000000000000042 host-relative=0000000000002000\n'

    def trace(self):
        return self.errors + ''.join(f'BenchFutexStack us_hex={t:016x}\n'+self.row for t in
                                     (1010000,1060000,1080000,1093000))+'BenchFutexStack sent=4\n'

    def test_phase_and_boundary(self):
        result = analyze(self.game,self.trace())
        self.assertEqual(result['skipped'],1)
        for group in ('slow-before','normal-before','normal-after'):
            self.assertEqual(result['pc_and_guest_offset'][group],{'402000/42':1})

    def test_repeated_wait_in_one_frame(self):
        errors = self.trace().replace('sent=4', 'us_hex=00000000000f6950\n' + self.row + 'BenchFutexStack sent=5')
        result = analyze(self.game,errors)
        self.assertEqual(result['pc_and_guest_offset']['slow-before'], {'402000/42':2})
        self.assertEqual(result['distinct_frames_by_chain']['slow-before'], {'402000/42':1})
        self.assertEqual(result['unambiguous_frames_full_log'], {'slow':1, 'normal':1})

    def test_incomplete(self):
        for bad in (self.trace().replace('sent=4','sent=5'),self.trace().replace(self.row,'',1)):
            with self.assertRaises(ValueError):
                analyze(self.game,bad)

    def test_ambiguous(self):
        result = analyze(self.game,self.trace()+'LatencyGuestCamera seq=3 ts_us=1015000\n')
        self.assertEqual(result['skipped'],2)
