import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_grounded_report import pressure_intervals


class Pressure(unittest.TestCase):
    def test_require_native_catalog_acceptance(self):
        from deck_grounded_report import catalog_import
        a = 'Shader catalog: preparing 8805 supplied recipes before play'
        b = 'Shader catalog: accepted 8805 pipeline recipes, imported 509 blobs'
        self.assertEqual(catalog_import(a + '\n' + b), dict(recipes=8805, imported_blobs=509))
        for log in ('', a, b, a + b + b, a + b.replace('8805', '8668')):
            self.assertIsNone(catalog_import(log))


    def test_straddling_frame_and_missing_or_reset_counter(self):
        samples = [dict(elapsed_s=i, memory_psi_total_us=dict(full=x))
                   for i, x in enumerate([20, 3020, 0, 100])]
        rows = list(pressure_intervals(samples, [(1.1, 200), (2.5, 100)]))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]['system_full_psi_ms'], 3)
        self.assertIsNone(rows[1]['system_full_psi_ms'])
        self.assertIsNone(rows[0]['process_major_faults'])

    def test_partial_window_and_scene_boundary(self):
        from deck_grounded_report import rank_windows
        base = dict(start=0, end=10, median_fps=30, max_ms=40, p95=34, p99=36,
                    over50=0, excess_ms=0)
        rows = [dict(base, start=10, end=11, median_fps=17), dict(base, max_ms=501),
                dict(base, start=11, end=21, max_ms=100)]
        r = rank_windows(dict(windows=rows), [(5, 21, 'play')])
        self.assertEqual([x['priority'] for x in r], [1, 3])
        self.assertEqual(rank_windows(dict(windows=rows)), [])
        phases = [(0, 10, 'loading'), (10, 21, 'cutscene')]
        self.assertEqual(len(rank_windows(dict(windows=rows), phases)), 2)
        self.assertEqual(rank_windows(dict(windows=rows), phases)[0]['phase'], 'cutscene')
        self.assertFalse(rank_windows(dict(windows=rows), phases + [(0, 21, 'loading')]))
        self.assertEqual(r[1]['phase'], 'play')

    def test_visible_phase_excludes_frame_spanning_load(self):
        from deck_grounded_report import screen
        from tempfile import TemporaryDirectory
        with TemporaryDirectory(dir='.') as folder:
            root = Path(folder)
            (root / 'manifest.json').write_text('{"status":"captured","duration_s":10}')
            for log in ('capture-game.log', 'capture-errors.log'):
                (root / log).touch()
            (root / 'frames.csv').write_text(
                'fps,frametime,elapsed\n1,1000,5100000000\n30,33,6000000000\n10,101,9900000000\n')
            self.assertFalse(screen(root)['rank'])
            report = screen(root, [(0, 5, 'loading'), (5, 10, 'play')])
            self.assertEqual(len(report['rank']), 1)
            row = report['rank'][0]
            self.assertEqual(row['max_ms'], 101)
            self.assertLess(row['excess_ms'], 70)
            self.assertEqual(row['priority'], 1)

    def test_enclosed_samples(self):
        from deck_grounded_report import peak_pressure
        samples = [dict(elapsed_s=i, vmstat=dict(pswpout=n)) for i, n in enumerate((2, 100, 100, 150))]
        intervals = list(pressure_intervals(samples, [(2.5, 2000)]))
        result = peak_pressure(intervals, 2.5, 2000)
        self.assertEqual(result['samples'], 1)
        self.assertEqual(result['swap_out_pages'], 0)
        self.assertIsNone(peak_pressure(intervals, 2.5, 750)['swap_out_pages'])

    def test_shader_summaries_exclude_duplicate_detail(self):
        from deck_grounded_report import shader_waits
        logs = ('Shaders: waited 186 ms for a compile\n'
                'Shaders: 0 draws skipped while compiling (live targets), 10 waits for a compile (295 ms in all, worst 186 ms)\n'
                'Shaders: 3 draws skipped while compiling (live targets), 2 waits for a compile (5 ms in all, worst 4 ms); top: target\n')
        self.assertEqual(shader_waits(logs), dict(reports=2, skipped_draws=3, waits=12,
                                                  total_ms=300, worst_ms=186))
        self.assertIsNone(shader_waits('')['worst_ms'])

    def test_video_gate(self):
        from deck_grounded_report import review_flags
        intro = dict(median_fps=60, max_ms=55)
        play = dict(median_fps=30, max_ms=630)
        self.assertIn('possible video-only capture', review_flags([], [intro]))
        self.assertEqual(review_flags(['Tower'], [intro, play]), ['review loading boundary'])
