import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_ab_report import interval, phases


class Timings(unittest.TestCase):
    def test_recorder_faults(self):
        from deck_ab_report import recorder_faults
        samples = [dict(elapsed_s=t,threads=[dict(name='gow3:DrawRec',tid=1,minor_faults=i*3,
                    major_faults=0,system_ticks=i)]) for i,t in enumerate((1.1,2.1,3.1))]
        flips = [1,1.1,2,3,3.1]
        r = recorder_faults(samples,flips,1,3)
        self.assertEqual((r['flips'],r['minor_per_flip']),(3,2))
        samples[1]['threads'][0]['tid']=2
        with self.assertRaises(ValueError):
            recorder_faults(samples,flips,1,3)

    def test_epilogue_uses_its_own_response_window(self):
        from deck_ab_report import paired_stick_response
        p = dict(rx=255, response_in_commanded_direction=True, camera_response_ms=12,
                 completion_observed_ms=46)
        a = [(43.02, p), (59.01, p)]
        b = [(43.01, dict(p, completion_observed_ms=45)), (59.02, p)]
        r = paired_stick_response(a, b, range(43, 58, 2))
        self.assertEqual(r['commands'], [1, 1])
        self.assertEqual(r['completion_observed_ms']['median_delta_ms'], -1)

    def test_train_pairing_keeps_missing_present_separate_from_camera(self):
        from deck_ab_report import paired_train_response
        p = dict(rx=255, response_in_commanded_direction=True, camera_response_ms=23,
                 completion_observed_ms=54)
        q = dict(p, rx=0, camera_response_ms=18, completion_observed_ms=None)
        r = paired_train_response([(55.01, p), (57.02, q)], [(57.01, dict(q, camera_response_ms=20))])
        self.assertEqual(r['camera_response_ms']['median_delta_ms'], 2)
        self.assertIsNone(r['completion_observed_ms']['median_delta_ms'])
        with self.assertRaises(ValueError):
            paired_train_response([(55, q)], [])
        with self.assertRaises(ValueError):
            paired_train_response([(55, p), (55.02, p)], [])

    def test_shaft_requires_early_device_misses_and_complete_coverage(self):
        from deck_ab_report import shaft_misses
        flip = lambda s: f'LatencyFrame ts_us={s*1000000}\n'
        request = lambda n: f'Staging dedicated miss: frame=21 type=0 request={n << 20}\n'
        early = flip(1) + request(32) + request(64) + flip(2)
        route = flip(43) + request(64) + flip(46) + flip(51)
        self.assertEqual(shaft_misses(early + route, 0)['dedicated_mib'], [64])
        self.assertFalse(shaft_misses(route, 0)['verified'])
        self.assertFalse(shaft_misses(early + flip(45), 0)['verified'])
        self.assertEqual(shaft_misses(early + route.replace('type=0', 'type=1'), 0)['dedicated_mib'], [])

    def test_driver_precedes_first_present_only_with_positive_evidence(self):
        import json, tempfile
        from deck_ab_report import first_flip_evidence
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            key = 'a'*16
            log = ['LatencyFrame ts_us=2000000 tick=2',
                   'Pipeline startup: precompiling the cached pipelines before the game']
            event = f'[compile-stage] kind=pipeline key={key} stage=driver_compile ms=145.000 end_us='
            def check(times):
                data = dict(key=key, run=folder.name, first_flip_us=2000000,
                            source=log+[event+str(t) for t in times])
                (folder/'pipeline-timeline.json').write_text(json.dumps(data))
                return first_flip_evidence(folder, key, 5)['all_before_first_flip']
            self.assertFalse(check([]))
            self.assertTrue(check([1000000]))
            self.assertFalse(check([1000000,6000000]))
            with self.assertRaises(ValueError):
                first_flip_evidence(folder, 'b'*16, 5)

    def test_shifted_pressure_burst_kept_separate_from_fixed_window(self):
        from deck_ab_report import pressure_burst
        samples = [dict(elapsed_s=t, VmSwap_mib=t, VmRSS_mib=100-t,
                        gtt_used_mib=2*t, process_major_faults=t,
                        memory_psi_total_us=dict(full=1000*max(t-25,0), some=1000*t))
                   for t in range(31)]
        row = pressure_burst(samples, [(i/10,100) for i in range(251,301)])
        self.assertEqual((row['start_s'],row['psi']['full_ms']), (25,5))
        self.assertEqual(row['delta']['VmSwap_mib'],5)
        self.assertEqual(row['median_fps'],10)
        self.assertIsNone(pressure_burst(samples, [])['median_fps'])

    def test_target_compile_crossing_window_and_late_repeat(self):
        from deck_ab_report import target_stages
        key = '2b585912fbcedbe6'
        line = f'[compile-stage] kind=pipeline key={key} stage=driver_gpl ms=190.000 end_us='
        log = '\n'.join([line+'107100000', line+'109000000', line.replace(key, 'a'*16)+'107000000'])
        result = target_stages(log, 10, key, [(89,97)])
        self.assertEqual(result['logged_pipeline_stages'], 3)
        self.assertEqual([x['overlaps'] for x in result['events']], [['89-97'], []])
        self.assertEqual(target_stages('', 10, key, [])['logged_pipeline_stages'], 0)

    def test_pressure_counters_use_observed_span(self):
        from deck_ab_report import memory_pressure
        samples = [dict(elapsed_s=t, memory_psi_total_us=dict(full=i*4500, some=i*9000))
                   for i,t in enumerate((0.2,0.5,1.1))]
        self.assertEqual(memory_pressure(samples),
                         dict(sample_span_s=.9, max_gap_s=.6, some_ms=18, full_ms=9))
        samples[-1]['memory_psi_total_us']['full'] = 1
        with self.assertRaises(ValueError):
            memory_pressure(samples)
        samples[-1].pop('memory_psi_total_us')
        with self.assertRaises(ValueError):
            memory_pressure(samples)

    def test_sustained_drop_not_hidden_by_overall_median(self):
        from deck_ab_report import worst_sustained
        frames = [(i/40,25) for i in range(1,401)]
        frames += [(10+i/20,50) for i in range(1,101)]
        frames += [(15+i/40,25) for i in range(1,401)]
        self.assertEqual(worst_sustained(frames,0,25)['fps'],20)
        self.assertIsNone(worst_sustained(frames,0,4))
        self.assertIsNone(worst_sustained(frames[:10],0,5))

    def test_clocks_and_memory(self):
        samples = [dict(elapsed_s=i/10, VmRSS_mib=2, VmSwap_mib=i%3, gtt_used_mib=4,
                        process_major_faults=i) for i in range(11)]
        rows = [(i/100, 10) for i in range(1,101)]
        r = interval({'native': rows, 'mango': None}, samples, 0, 1)
        self.assertIsNone(r['mango'])
        self.assertEqual(r['native']['fps'], 100)
        self.assertEqual(r['VmSwap_mib']['peak'], 2)
        with self.assertRaises(ValueError):
            interval({'native':rows[::-1]}, samples, 0, 1)
        with self.assertRaises(ValueError):
            interval({'native':rows}, samples[:4], 0, 1)

        from deck_ab_report import report_interval
        timing = report_interval({'native':rows}, samples[:4], 0, 1)
        self.assertIn('memory_unavailable', timing)
        self.assertNotIn('VmSwap_mib', timing)
        self.assertEqual(timing['native']['fps'], 100)
        with self.assertRaises(ValueError):
            report_interval({'native':rows[:40]}, samples[:4], 0, 1)

    def test_no_overlapping_windows_or_load_ranking(self):
        self.assertEqual(phases([(1,14),(14,50),(20,35),(55,71)]),
                         [(14,50,'play'),(55,71,'play')])
        self.assertEqual(phases([(10,25),(14,95)]), [(10,95,'play')])
