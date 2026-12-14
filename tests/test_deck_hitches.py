from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_hitches import analyze


class HitchTests(unittest.TestCase):
    def capture(self, rows):
        root = Path(__file__).resolve().parents[1] / 'work/benchmark-tests'
        root.mkdir(parents=True, exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=root)
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / 'frames.csv'
        path.write_text('frametime,elapsed\n' + ''.join(f'{ms},{ns}\n' for ms, ns in rows))
        return path

    def test_sustained_low_fps_and_telemetry_context(self):
        path = self.capture([(50, i * 50_000_000) for i in range(1, 101)])
        result = analyze(path, [{'elapsed_s': 2.5}])
        self.assertEqual(len(result['slow_episodes']), 1)
        episode = result['slow_episodes'][0]
        self.assertEqual((episode['start_s'], episode['end_s'], episode['min_fps_1s']), (1, 5, 20))
        self.assertEqual(episode['telemetry_indices'], [0])
        self.assertFalse(result['stalls'])

    def test_multisecond_freeze_not_lost_in_empty_bins(self):
        result = analyze(self.capture([(16, 16_000_000), (2500, 2_516_000_000), (16, 2_532_000_000)]))
        self.assertEqual(result['stalls'][0]['frame_ms'], 2500)
        self.assertAlmostEqual(result['stalls'][0]['start_s'], .016)

    def test_nonmonotonic_log_rejected(self):
        with self.assertRaises(ValueError):
            analyze(self.capture([(16, 32_000_000), (16, 16_000_000)]))

    def test_29fps_is_now_a_slow_episode(self):
        result = analyze(self.capture([(1000 / 29, round(i * 1e9 / 29)) for i in range(1, 175)]))
        self.assertEqual(result['slow_threshold_fps'], 30)
        self.assertTrue(any(e['sustained'] and e['min_fps_1s'] == 29 for e in result['slow_episodes']))
        self.assertEqual(result['frames_over_budget'], 174)
        self.assertEqual(result['frames_over_40ms'], 0)

    def test_empty_seconds_are_counted_as_zero_fps(self):
        result = analyze(self.capture([(16, 16_000_000), (3500, 3_516_000_000), (16, 3_532_000_000)]))
        self.assertEqual([w['fps'] for w in result['windows_1s']], [0, 0])
        self.assertTrue(result['slow_episodes'][0]['sustained'])

    def test_invalid_target_rejected(self):
        with self.assertRaises(ValueError):
            analyze(self.capture([(16, 16_000_000), (16, 32_000_000)]), target_fps=0)
