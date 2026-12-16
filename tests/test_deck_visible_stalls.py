import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_visible_stalls import correlate, native_rows


class VisibleStalls(unittest.TestCase):
    def test_native_stage_clock_does_not_depend_on_mango(self):
        from deck_visible_stalls import native_stages
        game = 'LatencyFrame ts_us=1000000\nLatencyFrame ts_us=1090000\n'
        errors = '[compile-stage] kind=pipeline key=0123456789abcdef stage=driver_gpl ms=63.0 end_us=1100000'
        gap, = native_stages(game, errors, 1)
        self.assertEqual(gap['driver_gpl_union_ms'], 53)
        with self.assertRaises(ValueError):
            native_stages(game+game, errors, 1)

    def test_slow_protect_splits_lock_and_apply_at_frame_boundary(self):
        from deck_visible_stalls import protect_evidence
        old = 'Slow GPU protect: bytes=65536 write=0 calls=2 read_lock_us=5000 apply_unlock_us=7000'
        rows = [dict(frame_gap=dict(end_s=t, gap_ms=10), clock_anchors=n)
                for t,n in ((.1,5),(.11,5),(.11,0))]
        protect_evidence(rows, old, 2)
        self.assertNotIn('slow_protect_overlaps', rows[0]['frame_gap'])
        protect_evidence(rows, old+' end_us=2106000 tid=129', 2)
        a,b = [x['frame_gap']['slow_protect_overlaps'][0] for x in rows[:2]]
        self.assertEqual((a['read_lock_ms'], a['apply_unlock_ms']), (5,1))
        self.assertEqual((b['read_lock_ms'], b['apply_unlock_ms'], b['tid']), (0,6,129))
        self.assertNotIn('slow_protect_overlaps', rows[2]['frame_gap'])

    def test_camera_split_requires_one_update_before_submit(self):
        from deck_visible_stalls import camera_split
        for times in ([], [1.01, 1.02], [1.04], [.99, 1.07]):
            gap = dict(before_final_submit_ms=30)
            camera_split(times, 10, 1, 1.06, gap, [])
            self.assertNotIn('before_guest_camera_ms', gap)
        gap = dict(before_final_submit_ms=30)
        camera_split([.9, 1.026, 1.06], 10, 1, 1.06, gap, [])
        self.assertEqual(gap['before_guest_camera_ms'], 26)
        self.assertEqual(gap['guest_camera_to_submit_ms'], 4)

    def test_worker_stages_require_alignment_and_keep_nested_intervals(self):
        from deck_visible_stalls import compile_evidence
        prefix = '[compile-stage] kind=pipeline key=e20ca4f979f28b3a stage='
        log = (prefix + 'gpl_fragment ms=155.000 end_us=2200000\n' +
               prefix + 'driver_gpl ms=170.000 end_us=2205000\n' +
               prefix + 'gpl_pre_raster ms=8.000 end_us=2100000\n')
        rows = [dict(frame_gap=dict(end_s=.2, gap_ms=100), clock_anchors=n) for n in (0, 7)]
        compile_evidence(rows, log, 2)
        self.assertNotIn('compile_stage_overlaps', rows[0]['frame_gap'])
        hits = rows[1]['frame_gap']['compile_stage_overlaps']
        self.assertEqual([(h['stage'], h['overlap_ms']) for h in hits],
                         [('gpl_fragment', 100), ('driver_gpl', 100)])
        self.assertEqual(hits[0]['duration_ms'], 155)

    def test_batch_is_clipped_and_parallel_jobs_count_once(self):
        from deck_visible_stalls import compile_evidence
        jobs = [(1, 'driver_gpl', 12, 118), (2, 'driver_gpl', 10, 106),
                (1, 'driver_gpl', 8, 110), (3, 'gpl_fragment', 25, 125),
                (4, 'driver_gpl', 12, 135)]
        log = ''.join(f'[compile-stage] kind=pipeline key={k:016x} stage={stage} '
                      f'ms={ms}.0 end_us={end*1000}\n' for k, stage, ms, end in jobs)
        gap = dict(end_s=.130, gap_ms=30)
        compile_evidence([dict(frame_gap=gap, clock_anchors=3)], log, 0)
        self.assertEqual(gap['driver_gpl_union_ms'], 25)
        self.assertEqual(gap['driver_gpl_keys'], [f'{k:016x}' for k in (1, 2, 4)])

    def test_wait_brackets_ignore_pre_capture_and_short_frames(self):
        from deck_visible_stalls import frame_gaps
        msg = 'Shaders: waited 159 ms for a compile: target 0xabc, 1280 px wide, drawn 3 frames in a row\n'
        log = (msg + 'LatencyFrame ts_us=1000000\n' + msg + 'LatencyFrame ts_us=1033000\n'
               + msg + 'LatencyFrame ts_us=1223000\nLatencyFrame ts_us=1343000\n')
        a, b = frame_gaps(log, 1)
        self.assertEqual(a['compile_waits_in_log'], [dict(ms=159, target='0xabc', width=1280, streak=3)])
        self.assertEqual(b['compile_waits_in_log'], [])
        self.assertEqual(a['long_submit_overlap_ms'], 0)

    def test_dedicated_misses_not_counted_as_ring_or_carried_across_frames(self):
        from deck_visible_stalls import frame_gaps
        log = ('LatencyFrame ts_us=1000000\n'
               'Staging dedicated miss: frame=2 type=0 request=33 held=1\n'
               'LatencyFrame ts_us=1033333\n'
               'Staging ring miss: frame=3 type=0 request=11187200 recording=5\n'
               'Staging dedicated miss: frame=3 type=0 request=22374400 held=0 wrong_size=0\n'
               'LatencyFrame ts_us=1122000\nLatencyFrame ts_us=1200000\n')
        first, second = frame_gaps(log, 1)
        self.assertEqual([m['request'] for m in first['dedicated_misses']], [22374400])
        self.assertEqual([m['request'] for m in first['ring_misses']], [11187200])
        self.assertEqual(second['dedicated_misses'], [])

    def test_nested_staging_scope(self):
        rows = list(native_rows('LatencyFrame ts_us=3500000\nStall: 103.0 ms frame\n'
            '       upload CPU prepare: host 0.1 ms, detile 60.4 ms, record 0.1 ms; '
            'nested staging allocation 60.3 ms; new staging host 0.0 MiB, device 24.0 MiB\n'
            'LatencyFrame ts_us=3600000\nStall: 100.0 ms frame\n', 1))
        self.assertEqual(rows[0]['staging_alloc_ms'], 60.3)
        self.assertEqual(rows[0]['new_host_mib'], 0)
        self.assertEqual(rows[0]['new_device_mib'], 24)
        self.assertNotIn('staging_alloc_ms', rows[1])

    def test_submit_overlap_is_clipped_and_not_double_counted(self):
        from deck_visible_stalls import frame_gaps
        log = "LatencyFrame ts_us=1000000\nLatencyFrame ts_us=1100000\n"
        for a, b in ((1080000,1120000),(980000,1040000),(1030000,1050000),(1055000,1056100)):
            log += f"LatencySubmitDone ts_us={a} release_us={b} wait_at_end=1\n"
        gap, = frame_gaps(log, 1)
        self.assertEqual(gap["long_submit_overlap_ms"], 70)
        self.assertIsNone(gap["submit_wait_ms"])

    def test_final_submit_split(self):
        from deck_visible_stalls import frame_gaps
        log = ("LatencyFrame ts_us=1000000\nLatencyFrame ts_us=1090000\n"
               "LatencySubmitDone ts_us=1086000 release_us=1090500 wait_at_end=1\n")
        gap, = frame_gaps(log, 1)
        self.assertEqual(gap['before_final_submit_ms'], 86)
        self.assertEqual(gap['final_submit_in_gap_ms'], 4)
        self.assertEqual(gap['long_submit_overlap_ms'], 0)
        gap, = frame_gaps(log + "LatencySubmitDone ts_us=1080000 release_us=1086000 wait_at_end=1\n", 1)
        self.assertIsNone(gap['before_final_submit_ms'])

    def test_downstream_samples(self):
        from deck_visible_stalls import guest_evidence
        rows = [dict(frame_gap=dict(end_s=2, gap_ms=100, submit_bounds_s=[1.95, 2]))]
        samples = [dict(monotonic_s=t, state="R", wchan="0", cpu_ns=100, ready_ns=200)
                   for t in (1.91, 1.96, 1.98, 2.01)]
        workers = {"vulkan": samples, "copy0": samples[:2], "copy1": samples}
        gap = guest_evidence(rows, "", 0, [], workers=workers)[0]["frame_gap"]
        self.assertEqual(gap["vulkan_during_submit"]["samples"], 2)
        self.assertEqual(gap["copy1_during_submit"]["samples"], 2)
        self.assertNotIn("copy0_during_submit", gap)

    def test_native_scope(self):
        rows = list(native_rows('LatencyFrame ts_us=3500000 address=0 tick=5\n'
            'Stall: 103.8 ms frame\n       ms in: protect 99.7, image create 0.1\n'
            'LatencyFrame ts_us=3530000\n       ms in: protect 2.2, image create 0.1', 1))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['protect_ms'], 99.7)
        self.assertEqual(rows[0]['native_end_s'], 2.5)

    def test_crossing_rejected_and_ambiguity_preserved(self):
        n = dict(native_end_s=2.515, native_ms=103.8)
        f = [(1.0, 900), (2.05, 105), (2.5, 103.45), (3.0, 45)]
        phases = [(0, 2, 'loading'), (2, 4, 'cutscene')]
        rows = list(correlate(f, phases, [n, n], [(2.4, 2.7)]))
        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0]['native'])
        self.assertTrue(rows[0]['screenshot_overlap'])
        self.assertEqual(list(correlate(f, phases, [n], []))[0]['native'], n)
        self.assertEqual(list(correlate(f, [], [n], [])), [])


    def test_submit_logged_after_frame_and_ambiguous_gap(self):
        from deck_visible_stalls import attach_gaps, frame_gaps
        log = ('LatencyFrame ts_us=1000000\nStaging ring miss: frame=3 type=0 request=11187200\n'
               'LatencyFrame ts_us=1215000\n'
               'LatencySubmitDone ts_us=1007000 release_us=1217000 wait_at_end=1\n'
               'LatencyFrame ts_us=1315000\n')
        gaps = list(frame_gaps(log, 1))
        self.assertEqual(gaps[0]['submit_wait_ms'], 210)
        self.assertEqual(gaps[0]['ring_misses'][0]['request'], 11187200)
        self.assertEqual(gaps[1]['ring_misses'], [])
        rows = [dict(ms=215.1, at_s=.2)]
        self.assertEqual(attach_gaps(rows, gaps)[0]['frame_gap'], gaps[0])
        self.assertIsNone(attach_gaps(rows, gaps + gaps)[0]['frame_gap'])

    def test_guest_gap_needs_consecutive_pose_and_same_view(self):
        from deck_visible_stalls import guest_evidence
        rows = [dict(frame_gap=dict(end_s=2.8, gap_ms=800))]
        log = 'LatencyGuestCamera seq=7 ts_us=3020000 view=ab\nLatencyGuestCamera seq=8 ts_us=3801000 view=ab'
        tasks = [dict(monotonic_s=t, state='S', wchan='futex', cpu_ns=100, ready_ns=200)
                 for t in (2.9, 3.2, 3.6, 3.9)]
        gap = guest_evidence(rows, log, 1, tasks)[0]['frame_gap']
        self.assertEqual(gap['guest_update_gap_ms'], 781)
        self.assertEqual(gap['main_thread']['waits'], {'futex': 2})
        for altered in (log.replace('seq=8', 'seq=9'), log[:-1] + 'c'):
            self.assertIsNone(guest_evidence(rows, altered, 1, tasks)[0]['frame_gap']['guest_update_gap_ms'])

    def test_futex_tags(self):
        from deck_bench import futex_tag
        from deck_visible_stalls import scheduler_samples
        from unittest.mock import MagicMock
        task, tags = MagicMock(), {}
        read = task.__truediv__.return_value.read_text
        def tag(line):
            read.return_value = line
            return futex_tag(task, "futex_do_wait", tags)
        self.assertEqual([tag(x) for x in ("running", "202 0xab 0x81", "202 0xab 0x89",
                         "202 0xab 0", "202 0xcd 0x80")], ["", "", "F1", "F1", "F2"])
        read.side_effect = PermissionError()
        self.assertEqual(tag(""), "")
        rows = [dict(monotonic_s=t, state="S", wchan="futex", cpu_ns=0,
                     ready_ns=0, futex_tag=f) for t, f in enumerate(["F1", "", "F2"])]
        self.assertEqual(scheduler_samples(rows, 0, 0, 2)["futex_tags"], {"F1": 1})

    def test_recorder_is_separate_and_clipped_to_submit(self):
        from deck_visible_stalls import guest_evidence
        rows = [dict(frame_gap=dict(end_s=2, gap_ms=100, submit_bounds_s=[1.95, 2]))]
        tasks = [dict(monotonic_s=t, state="R", wchan="0", cpu_ns=100, ready_ns=200)
                 for t in (1.91, 1.96, 1.98, 2.01)]
        gap = guest_evidence(rows, "", 0, [], [], tasks)[0]["frame_gap"]
        self.assertEqual(gap["draw_recorder_during_submit"]["samples"], 2)
        self.assertNotIn("gpu_command_thread_during_submit", gap)

    def test_submit_samples_only_inside_unique_wait(self):
        from deck_visible_stalls import guest_evidence, frame_gaps
        line = 'LatencySubmitDone ts_us=1060000 release_us=1100000 wait_at_end=1\n'
        tasks = [dict(monotonic_s=t, state='S', wchan='futex', cpu_ns=100, ready_ns=200)
                 for t in (1.01, 1.07, 1.09, 1.12)]
        for count in (1, 2):
            log = 'LatencyFrame ts_us=1000000\n'+line*count+'LatencyFrame ts_us=1100000'
            gap, = frame_gaps(log, 1)
            guest_evidence([dict(frame_gap=gap)], '', 1, [], tasks)
            self.assertNotIn('main_thread', gap)
            key = 'gpu_command_thread_during_submit'
            if count == 1:
                self.assertEqual(gap[key]['samples'], 2)
                self.assertEqual(gap[key]['covered_ms'], 20)
            else:
                self.assertNotIn(key, gap)

    def test_ring_timeout_only_once_within_recovery_tolerance(self):
        from deck_visible_stalls import match_gpu_timeouts
        rows = [dict(at_s=193.129, ms=5190), dict(at_s=193.16, ms=30)]
        line = '[44233.810495] deck kernel: amdgpu: ring gfx_0.0.0 timeout, but soft recovered'
        match_gpu_timeouts(rows, 44040.655, line)
        self.assertEqual(rows[0]['amdgpu_timeout_s'], [193.155495])
        self.assertNotIn('amdgpu_timeout_s', rows[1])
        match_gpu_timeouts(rows, 44039, line)
        self.assertEqual(len(rows[0]['amdgpu_timeout_s']), 1)

    def test_dense_alignment_uses_independent_sequences(self):
        from deck_visible_stalls import clock_alignment
        frames, lines = [], []
        for i in range(5):
            t = (i+1)*1000
            lines.append(f'LatencyFrame ts_us={(t+55)*1000}')
            for ms in (33, 33, 32, 31, 44):
                t += ms
                frames.append((t/1000, ms))
                lines.append(f'LatencyFrame ts_us={(t+55)*1000}')
            # Duplicate isolated matches for each interval.
            lines.append(f'LatencyFrame ts_us={(t+99)*1000}')
        log = '\n'.join(lines)
        result = clock_alignment(frames, log, 0)
        self.assertAlmostEqual(result[0], .055)
        self.assertEqual(result[1], 5)
        self.assertIsNone(clock_alignment(frames[:-1], log, 0))
        shifted = [(t + (.01 if t > 5 else 0), ms) for t, ms in frames]
        self.assertIsNone(clock_alignment(shifted, log, 0))

    def test_alignment_excludes_stalls_and_inconsistent_offsets(self):
        from deck_visible_stalls import clock_alignment
        frames = [(t, 44) for t in range(1, 6)]
        log = ''.join(f'LatencyFrame ts_us={t*1000000+v}\n'
                      for t in range(1, 7) for v in (12000, 56000))
        self.assertIsNone(clock_alignment(frames[:-1]+[(5, 76)], log, 0))
        self.assertIsNone(clock_alignment(frames+[(6.02, 44)], log, 0))
        offset, count = clock_alignment(frames+[(6.02, 76)], log, 0)
        self.assertEqual(count, 5)
        self.assertAlmostEqual(offset, .056)
