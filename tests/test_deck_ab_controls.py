import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_ab_controls import CASES, controls


class MatchedControls(unittest.TestCase):
    def test_industrial_auto_profile_is_independent_of_staging(self):
        from deck_ab_controls import case
        for card in ('shaft-0703', 'upper-0703'):
            section, switches, flags = case(card, False)
            self.assertEqual((section, flags), ('Section_Industrial', '000'))
            self.assertEqual(set(switches), {'GOW3_RETAIN_DESCENT_LEVEL', 'GOW3_RETAIN_TRIPLET_LEVEL'})
        self.assertEqual(case('0703', True)[2], '000')

    def test_combined_train_case(self):
        from deck_ab_controls import case
        section, switches, expected = case('copy-0402', False)
        self.assertEqual((section, expected), ('Trains','111'))
        self.assertEqual(set(switches), {'KZSF_TIMER_LABEL_LEVEL','GOW3_GUARDED_COPY_LEVEL','GOW3_DIRECT_COPY_LEVEL'})

    def test_only_declared_switches_may_differ(self):
        for card, (section, switches, _) in CASES.items():
            env = dict(KZSF_NATIVE_FRAME_PACING='1', KZSF_INIT_NATIVE_LOCK='1', GOW3_BENCH_SURVIVAL='1')
            route = dict(requested_chapter=int(card[:2]), requested_checkpoint=int(card[2:]),
                         settings=dict(lod_distance='50'), expected_asset_levels=['test'])
            keys = ('build_sha256 runtime_probe_sha256 runtime_gpu_sha256 snapshot_sha256 cache_seed '
                    'profile renderdoc_layer hz warmup_s duration_s gpu_clock_policy capture_tool_sha256')
            m = dict.fromkeys(keys.split(), 'same')
            m.update(status='captured', interactive=False, frame_generation=False, resolution='720p',
                     power_state_stable=True, temperature_limit_c=80, route=route, overrides=env,
                     level_asset_identity=['test'], cache_state='seeded')
            a = controls(m, card, False)
            with self.assertRaises(ValueError):
                controls(m, card, True)
            env.update(dict.fromkeys(switches, section))
            self.assertEqual(a, controls(m, card, True))
            env['GOW3_FPS_LIMIT'] = '30'
            self.assertNotEqual(a, controls(m, card, True))
            m['level_asset_identity'] = ['epilogue']
            with self.assertRaises(ValueError):
                controls(m, card, True)
