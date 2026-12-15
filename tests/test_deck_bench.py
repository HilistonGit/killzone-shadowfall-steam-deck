import importlib.util
from pathlib import Path
import sys
import unittest
import tempfile
import threading
import time
from unittest.mock import patch, Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import deck_bench as bench
import deck_bench_report as report
import deck_bench_suite as suite
from deck_profilers import Profilers
import json


class DeckBenchTests(unittest.TestCase):
    def test_first_train_command_requires_adjacent_camera_updates(self):
        from deck_train_phase import first_train_press
        events = [dict(action='input', input='r3', elapsed_s=2)]
        log = ('LatencyGuestCamera seq=164 ts_us=2990000 view=abc\n'
               'LatencyGuestCamera seq=165 ts_us=3030000 view=abc\n')
        self.assertEqual(first_train_press(events, log, 1)['seq_before'], 164)
        self.assertIsNone(first_train_press(events, log.replace('165', '166'), 1))
        self.assertIsNone(first_train_press(events, log.replace('3030000', '3200000'), 1))

    def test_guest_sequence_anchor_skips_old_data_and_rejects_late_or_missing_frames(self):
        process = Mock()
        process.poll.return_value = None
        with tempfile.TemporaryDirectory() as folder, patch.object(bench.time, 'monotonic', return_value=2):
            path = Path(folder)/'errors.log'
            old = b'LatencyGuestCamera seq=77 ts_us=1 view=b\n'
            for seq, stamp in ((1, 1990000), (1, 1700000), (2, 1990000)):
                path.write_bytes(old + b'LatencyGuestCamera seq=0 ts_us=1950000 view=a\n'
                                 + f'LatencyGuestCamera seq={seq} ts_us={stamp} view=a\n'.encode())
                if seq == 1 and stamp == 1990000:
                    anchor = bench.wait_camera_sequence(path, len(old), process, 1)
                    self.assertAlmostEqual(anchor['age_ms'], 10)
                    self.assertEqual(anchor['view'], 'a')
                else:
                    with self.assertRaises(RuntimeError):
                        bench.wait_camera_sequence(path, len(old), process, 1)

    def test_disposable_cache_plan_cannot_delete_seed_dependency(self):
        plan = {'remove_private_caches': True, 'runs': [
            {'name': 'source', 'cache': 'cold'},
            {'name': 'consumer', 'cache': 'seeded', 'cache_seed': 'source'}]}
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(ValueError, 'cache seeds'):
                suite.commands(plan, Path(folder))

    def test_disposable_seeded_caches_preserve_external_source(self):
        plan = {'remove_private_caches': True, 'runs': [
            {'name': 'a', 'cache': 'seeded', 'cache_seed': 'existing-source'},
            {'name': 'b', 'cache': 'seeded', 'cache_seed': 'existing-source'}]}
        with tempfile.TemporaryDirectory() as folder:
            commands = suite.commands(plan, Path(folder))
            self.assertEqual(len(commands), 2)
            for command in commands:
                self.assertEqual(command[command.index('--cache-seed')+1], 'existing-source')

    def test_mprotect_only_trace_is_valid_without_futex(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            profiler = Profilers(path, path, 'syscall-stacks', 30, stack_filter='mprotect')
            profiler.capture = Mock()
            profiler.capture.poll.return_value = 0
            profiler.log = Mock()
            (path/'syscalls-stacks.txt').write_text('08:00:00 mprotect(0x100000, 4096, PROT_READ) = 0 <0.0001>')
            profiler.finish()
            (path/'syscalls-stacks.txt').write_text('strace: attached, but no calls recorded')
            with self.assertRaisesRegex(RuntimeError, 'No syscall evidence'):
                profiler.finish()

    def test_gamescope_focus_requires_exact_native_process(self):
        props = 'GAMESCOPE_FOCUSED_WINDOW(CARDINAL) = 42\nGAMESCOPE_FOCUSABLE_WINDOWS(CARDINAL) = 42, 100, 123, 99, 769, 456\n'
        self.assertTrue(bench.focused_game(props, 123))
        self.assertFalse(bench.focused_game(props, 456))
        self.assertFalse(bench.focused_game(props.replace('= 42\n', '= 99\n'), 123))
        self.assertFalse(bench.focused_game('', 123))

    def setUp(self):
        self.scratch = Path(__file__).resolve().parents[1] / 'work/benchmark-tests'
        self.scratch.mkdir(parents=True, exist_ok=True)

    def test_automatic_survival_overrides_legacy_disabled_plan(self):
        for overrides in ({}, {'GOW3_BENCH_SURVIVAL': '0'}, {'GOW3_BENCH_SURVIVAL': '1'}):
            self.assertEqual(bench.survival_overrides(False, overrides)['GOW3_BENCH_SURVIVAL'], '1')
        self.assertEqual(bench.survival_overrides(True, {})['GOW3_BENCH_SURVIVAL'], '0')
        with self.assertRaises(ValueError):
            bench.survival_overrides(True, {'GOW3_BENCH_SURVIVAL': '1'})
        with self.assertRaises(ValueError):
            bench.survival_overrides(False, {'GOW3_BENCH_SURVIVAL': 'bad'})

    def test_replay_releases_input_while_main_thread_is_blocked(self):
        with tempfile.TemporaryDirectory(dir=self.scratch) as folder:
            path = Path(folder) / 'pad'
            process = Mock()
            process.poll.return_value = None
            route = bench.RouteReplay(path, [{'at_s': 0, 'input': 'cross', 'seconds': .03}],
                                      time.monotonic(), .15, process)
            time.sleep(.2)
            route.close()
            self.assertIsNone(route.error)
            self.assertEqual([e['action'] for e in route.events], ['input', 'release'])
            self.assertEqual(path.read_text().strip(), bench.NEUTRAL)

    def test_stat_name_with_spaces_and_parentheses(self):
        fields = ['S'] + ['0']*10 + ['100', '25'] + ['0']*10
        self.assertEqual(bench.proc_ticks('42 (thread (name)) ' + ' '.join(fields)), 125)

    def test_cpu_percent_is_per_core(self):
        rows = [{'elapsed_s': 0, 'threads': [{'tid': 7, 'name': 'GpuComm', 'ticks': 10}]},
                {'elapsed_s': 2, 'threads': [{'tid': 7, 'name': 'GpuComm', 'ticks': 110}]}]
        result = bench.telemetry_summary(rows, 100)
        self.assertEqual(result['threads'][0]['cpu_pct_one_core'], 50)

    def test_split_user_and_kernel_ticks(self):
        rows = [{'elapsed_s': 0, 'threads': [{'tid': 7, 'name': 'GpuComm', 'ticks': 10, 'user_ticks': 8, 'system_ticks': 2}]},
                {'elapsed_s': 2, 'threads': [{'tid': 7, 'name': 'GpuComm', 'ticks': 110, 'user_ticks': 88, 'system_ticks': 22}]}]
        r = bench.telemetry_summary(rows, 100)['threads'][0]
        self.assertEqual(r['user_cpu_pct_one_core'], 40)
        self.assertEqual(r['system_cpu_pct_one_core'], 10)

    def test_pad_release_keeps_sticks_neutral(self):
        with tempfile.TemporaryDirectory(dir=self.scratch) as folder:
            path = Path(folder) / 'pad'
            bench.pad(path, 'cross', hold=.001)
            self.assertEqual(path.read_text().strip(), bench.NEUTRAL)

    def test_route_axis_overrides_neutral(self):
        with tempfile.TemporaryDirectory(dir=self.scratch) as folder:
            path = Path(folder) / 'pad'
            bench.pad(path, 'rx=195', hold=0)
            axes = dict(token.split('=') for token in path.read_text().split())
            self.assertEqual(axes['rx'], '195')
            self.assertEqual(axes['ly'], '128')

    def test_thermal_fail_closed(self):
        self.assertIsNone(bench.thermal_reason(80))
        self.assertIsNotNone(bench.thermal_reason(80.1))
        self.assertIsNotNone(bench.thermal_reason(None))

    def test_renderdoc_requires_actual_capture(self):
        with tempfile.TemporaryDirectory(dir=self.scratch) as folder:
            path = Path(folder)
            with self.assertRaises(RuntimeError):
                Profilers(path, path, 'renderdoc', 15).finish()

    def test_missing_tracy_tools_fail_before_launch(self):
        with tempfile.TemporaryDirectory(dir=self.scratch) as folder:
            path = Path(folder)
            with self.assertRaises(ValueError):
                Profilers(path, path, 'tracy', 15).environment()

    def test_renderdoc_layer_is_private_and_original_unchanged(self):
        with tempfile.TemporaryDirectory(dir=self.scratch) as folder:
            root = Path(folder)
            package = root / 'profilers/renderdoc_1.47'
            package.mkdir(parents=True)
            (package / 'librenderdoc.so').write_bytes(b'test fixture')
            layer = package / 'renderdoc_capture.json'
            original = json.dumps({'layer': {'library_path': 'relative.so'}})
            layer.write_text(original)
            dest = root / 'run'
            dest.mkdir()
            env = Profilers(root, dest, 'renderdoc', 15).environment()
            self.assertEqual(Path(env['VK_LAYER_PATH']), dest / 'vulkan-layers')
            self.assertEqual(layer.read_text(), original)
            generated = json.loads((dest / 'vulkan-layers/renderdoc.json').read_text())
            self.assertEqual(generated['layer']['library_path'], str((package / 'librenderdoc.so').resolve()))

    def test_renderdoc_waits_for_completion_with_deadline(self):
        with tempfile.TemporaryDirectory(dir=self.scratch) as folder:
            dest = Path(folder)
            p = Profilers(dest, dest, 'renderdoc', 15)
            self.assertFalse(p.frame_pending())
            p.trigger_frame()
            self.assertTrue(p.frame_pending())
            p.frame_deadline = 0
            with self.assertRaises(RuntimeError):
                p.frame_pending()
            (dest / 'renderdoc.trigger.done').write_text('complete')
            self.assertFalse(p.frame_pending())

    def test_watchdog_kills_only_owned_group_and_records_abort(self):
        with tempfile.TemporaryDirectory(dir=self.scratch) as folder:
            w = bench.Watchdog.__new__(bench.Watchdog)
            w.process = Mock(pid=12345)
            w.process.poll.return_value = None
            w.dest, w.limit, w.deadline = Path(folder), 75, float('inf')
            w.done, w.reason = threading.Event(), None
            with patch.object(bench, 'temperature', return_value=76), \
                 patch.object(bench.os, 'killpg', create=True) as kill, \
                 patch.object(bench.signal, 'SIGKILL', 9, create=True), \
                 patch.object(bench.time, 'sleep'):
                w.watch()
            self.assertEqual([call.args[0] for call in kill.call_args_list], [12345, 12345])
            self.assertTrue((w.dest / 'abort.json').is_file())

    def test_suite_refuses_overwriting_evidence(self):
        with tempfile.TemporaryDirectory(dir=self.scratch) as folder:
            root = Path(folder)
            (root / 'bench/runs/existing').mkdir(parents=True)
            with self.assertRaises(ValueError):
                suite.commands({'runs': [{'name': 'existing'}]}, root)

    def test_partial_native_window_discarded(self):
        r = report.native_summary('Frame stats: 1.0 FPS\nFrame stats: 30.0 FPS\n')
        self.assertEqual(r['guest_fps']['median'], 30)

    def test_gpu_labels(self):
        r = report.native_summary('  2.000 ms/frame 4.0/frame  render pass\n  4.000 ms/frame 4.0/frame  render pass\n')
        self.assertEqual(r['gpu_profile_labels'][0]['median_ms'], 3)

    def runs(self):
        m = dict(profile='none', build_sha256='build', resolution='native', settings_sha256='settings', overrides={})
        return ({'name': 'a', 'manifest': dict(m), 'metrics': {'average_fps': 30}},
                {'name': 'b', 'manifest': dict(m), 'metrics': {'average_fps': 33}})

    def test_compare_no_profile_as_baseline(self):
        a, b = self.runs()
        b['manifest']['profile'] = 'gpu'
        with self.assertRaises(ValueError):
            report.compare([a], [b])

    def test_changed_capture_instrumentation_rejected(self):
        a, b = self.runs()
        a['manifest']['capture_tool_sha256'] = 'old'
        b['manifest']['capture_tool_sha256'] = 'new'
        with self.assertRaises(ValueError):
            report.compare([a], [b])

    def test_config_experiment_explicit(self):
        a, b = self.runs()
        b['manifest']['resolution'] = '720p'
        with self.assertRaises(ValueError):
            report.compare([a], [b])
        r = report.compare([a], [b], diagnostic=True)
        self.assertEqual(r['kind'], 'configuration diagnostic')
        self.assertAlmostEqual(r['metrics']['average_fps']['delta_pct'], 10)

    def test_same_build_repetitions_and_different_build_allowed(self):
        a, b = self.runs()
        b['manifest']['build_sha256'] = 'new-build'
        self.assertEqual(report.compare([a], [b])['kind'], 'same-settings A/B')


if __name__ == '__main__':
    unittest.main()
