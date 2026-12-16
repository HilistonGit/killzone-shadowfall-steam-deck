from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
from deck_profile_proof import evidence


class ProfileProof(unittest.TestCase):
    def test_pair_requires_one_frame(self):
        events = [dict(event='SectionProfile: name=Trains timer_labels=1 guarded_copy=1 direct_copy=1')]
        log = ''.join(f'Trains pair: claim type={t} frame=42 size=67108864 remaining=0\n' for t in (0,1))
        self.assertEqual(evidence('04-02', events, log)['pair_frame'], 42)
        for bad in (log.replace('42','41',1), log.replace('type=1','type=0'), log*2):
            with self.assertRaises(ValueError):
                evidence('04-02', events, bad)
        with self.assertRaises(ValueError):
            evidence('04-02', [], log)

    def test_wall_requires_both_windows(self):
        events = [dict(event='SectionProfile: name=Section_Wall timer_labels=1 guarded_copy=1 direct_copy=1')]
        log = 'Staging retain24: frame=6448 index=3\n' + ''.join(
            f'Staging descent: frame={n} size32=1 size64=0 ring=14 age=2900\n' for n in (6300,7500))
        self.assertEqual(evidence('05-01', events, log)['idle_ticks'], 2900)
        with self.assertRaises(ValueError):
            evidence('05-01', events, log.replace('2900','1300',1))
