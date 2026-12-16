from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from deck_frame_phases import phases


class FramePhases(unittest.TestCase):
    game = ''.join(f'LatencyFrame ts_us={t}\nLatencySubmitDone ts_us={t-17000} release_us={t+1000} wait_at_end=1 previous_done_us={t-17000} submitted_us={t-16000}\n'
                   for t in (100000,133000,193000))
    errors = 'LatencyGuestCamera seq=1 ts_us=106000\nLatencyGuestCamera seq=2 ts_us=160000'

    def test_slow_phase(self):
        r = phases(self.game,self.errors,100000,193000)
        self.assertEqual(r['all_ms']['n'],2)
        self.assertEqual(r['slow_ms'],dict(n=1,frame=60,before_camera=26,to_submit=16,submit=1,wait=17))

    def test_ambiguous_camera(self):
        r = phases(self.game,self.errors+'\nLatencyGuestCamera seq=3 ts_us=165000',100000,193000)
        self.assertEqual((r['total'],r['all_ms']['n'],r['slow_ms']['n']),(2,1,0))

    def test_bad_release(self):
        with self.assertRaises(ValueError):
            phases(self.game.replace('release_us=134000','release_us=148000'),self.errors,100000,193000)

    def test_late_camera(self):
        r = phases(self.game,self.errors.replace('160000','177000'),100000,193000)
        self.assertEqual(r['all_ms']['n'],1)

    def test_deadline_overlap_clipped_to_phase(self):
        note = 'BenchDeadline begin_us=133000 end_us=148000 target_us=147000'
        r = phases(self.game,self.errors+'\n'+note,100000,193000)
        self.assertEqual(r['slow_ms']['deadline_wait'],14)
        self.assertEqual(r['slow_ms']['deadline_max_ms'],14)
        self.assertEqual(r['slow_ms']['deadline_positive'],1)
        self.assertEqual(r['slow_ms']['unattributed_before_camera'],12)
        with self.assertRaises(ValueError):
            phases(self.game,self.errors+'\n'+note+'\n'+note,100000,193000)

    def test_missed_deadline_is_not_a_sleep(self):
        note = 'BenchDeadline begin_us=134000 end_us=134500 target_us=120000'
        r = phases(self.game,self.errors+'\n'+note,100000,193000)
        self.assertEqual(r['slow_ms']['deadline_wait'],0)

    def test_partial_deadline_coverage(self):
        note = 'BenchDeadline begin_us=101000 end_us=104000 target_us=104000'
        r = phases(self.game,self.errors+'\n'+note,100000,193000)
        self.assertEqual(r['all_ms']['deadline_samples'],1)
        self.assertEqual(r['all_ms']['deadline_wait'],3)
        self.assertEqual(r['slow_ms']['deadline_samples'],0)
        self.assertNotIn('deadline_wait',r['slow_ms'])

    def test_unmatched_peak_is_not_replaced_by_a_shorter_frame(self):
        r = phases(self.game,self.errors.replace('160000','177000'),100000,193000)
        self.assertEqual(r['peak'],dict(end_us=193000,frame_us=60000,phases_ms=None))

    def test_peak_wait_in_milliseconds(self):
        note = 'BenchDeadline begin_us=134000 end_us=148000 target_us=147000'
        r = phases(self.game,self.errors+chr(10)+note,100000,193000)
        self.assertEqual(r['peak']['phases_ms']['deadline_wait'],14)
        self.assertEqual(r['peak']['phases_ms']['to_submit'],16)

    def test_submit_beginning_after_flip_does_not_hide_peak(self):
        extra = 'LatencySubmitDone ts_us=197000 release_us=197015 wait_at_end=1 previous_done_us=197000 submitted_us=197015'
        r = phases(self.game+extra,self.errors,100000,193000)
        self.assertEqual(r['peak']['phases_ms']['wait'],17)
        ambiguous = extra.replace('197000','190000').replace('submitted_us=197015','submitted_us=191000')
        r = phases(self.game+ambiguous,self.errors,100000,193000)
        self.assertIsNone(r['peak']['phases_ms'])
