import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_follow import check
from deck_grounded_campaign import priority_plan, PRIORITY


class Follow(unittest.TestCase):
    def test_motion(self):
        def samples(z):
            poses = [dict(elapsed_since_hook_s=i / 4, xyz=[i / 4, 0, i*z]) for i in range(20)]
            log = ''.join("BenchAnchor elapsed=%.3f xyz=%.3f,0,%.3f\n" %
                          (i/4, i/4, i*z) for i in range(20))
            return log, poses
        self.assertEqual(check(*samples(0), 'surface')['samples'], 20)
        with self.assertRaises(ValueError):
            check(*samples(0), 'vertical')
        log, poses = samples(.25)
        self.assertEqual(check(log, poses, 'vertical')['span_xyz'][2], 4.75)
        poses[2]['xyz'][2] += 1
        with self.assertRaises(ValueError):
            check(log, poses, 'vertical')

    def test_camera_only_after_intro(self):
        scenes, plan = priority_plan('test', 'build', 'seed', '/bench')
        for card, run in zip(PRIORITY, plan['runs'], strict=True):
            env = run['env']
            scene = scenes[run['scenario']]
            if card in ('01-02', '02-01', '06-01', '07-01'):
                self.assertNotIn('GOW3_BENCH_FLIGHT', env)
                continue
            self.assertLess(max(scene['screenshots_s']), run['seconds'])
            self.assertTrue(scene['flight_capture_start'])
            self.assertEqual(env['GOW3_BENCH_FOLLOW'], 'vertical' if card == '03-02' else 'surface')
            start, length, *axes = map(float, env['GOW3_BENCH_FLIGHT'].split(','))
            self.assertFalse(any(axes))
            self.assertLess(start + length, run['seconds'])
            self.assertGreaterEqual(start, {'04-01':175, '05-01':84, '04-03':76}.get(card, 14))
            end = 0
            for event in scene['capture']:
                self.assertGreaterEqual(event['at_s'], end)
                end = event['at_s'] + event['seconds']
            self.assertLessEqual(end, run['seconds'])

