import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_ab_controls import CASES, RETENTION, controls


class MatchedControls(unittest.TestCase):
    def test_cinematic_catalog_does_not_prove_flight(self):
        from deck_ab_controls import check_packaged_catalog, check_embedded
        manifest = dict(build_sha256='a'*64, overrides={})
        log = ('Shader catalog: preparing 8683 supplied recipes before play\n'
               'Shader catalog: accepted 8683 pipeline recipes, imported 238 blobs;')
        args = manifest, log, 'a'*64, 8683
        check_packaged_catalog(*args)
        with self.assertRaises(ValueError):
            check_embedded(*args)
        manifest['overrides']['KZSF_SHADER_CATALOG_DIR'] = '/external'
        with self.assertRaises(ValueError):
            check_packaged_catalog(*args)

    def test_final_train_switches(self):
        from deck_ab_controls import case
        section, switches, flags = case('final-0402', False)
        self.assertEqual((section, flags), ('Trains','111'))
        self.assertEqual(set(switches), {'GOW3_PREPARE_PAIR_LEVEL','KZSF_TIMER_LABEL_LEVEL',
                                        'GOW3_GUARDED_COPY_LEVEL','GOW3_DIRECT_COPY_LEVEL'})

    def test_maintenance_clean_interval(self):
        from deck_ab_controls import check_clean_window, case
        self.assertEqual(case('clean-0704', False),case('reuse-0704', False))
        shots = [dict(action='screenshot',index=i,elapsed_s=t,begin_monotonic_ns=t*10**9,
                      end_monotonic_ns=t*10**9+500000000) for i,t in enumerate((10,15,47,56))]
        check_clean_window(shots)
        with self.assertRaises(ValueError):
            check_clean_window(shots[:-1])
        shots[1]['end_monotonic_ns'] = 18*10**9
        with self.assertRaises(ValueError):
            check_clean_window(shots)

    def test_backing(self):
        from deck_ab_controls import check_backing, case
        self.assertEqual(case('backing-0701', False), ('Section_SpaceWeld', ('GOW3_STREAM_BACKING_LEVEL',), '111'))
        self.assertEqual(case('backing-0401', False)[0], 'Courtyard')
        log = 'StreamBacking: 128 KiB cumulative'
        self.assertEqual(check_backing({}, log, True), 128)
        self.assertEqual(check_backing({}, '', False), 0)
        for env, text, arm in [({},log,False),({},'',True),({},'StreamBacking: ?',False),
                               ({'KZSF_ISOLATE_TIMER_PAGE':'1'},log,True)]:
            with self.assertRaises(ValueError):
                check_backing(env, text, arm)

    def test_stream_controls(self):
        from deck_ab_controls import check_train_stream
        env = dict(KZSF_TIMER_LABEL_LEVEL='Trains', GOW3_GUARDED_COPY_LEVEL='Trains',
                   GOW3_DIRECT_COPY_LEVEL='Trains', GOW3_PREPARE_PAIR_LEVEL='Trains',
                   GOW3_TRACE_STAGING_MISSES='1', KZSF_COURTYARD_PROFILE='auto')
        log = 'Staging train stream: frame=2100 ring=5'
        check_train_stream(env, log, True)
        check_train_stream(env, '', False)
        for key in env:
            with self.assertRaises(ValueError):
                check_train_stream({**env, key:'off'}, log, True)
        with self.assertRaises(ValueError):
            check_train_stream(env, '', True)
        with self.assertRaises(ValueError):
            check_train_stream(env, log, False)
        with self.assertRaises(ValueError):
            check_train_stream(dict(env,GOW3_RETAIN_PLATFORM_LEVEL='Trains'),log,True)

    def test_industrial_auto_profile_is_independent_of_staging(self):
        from deck_ab_controls import case
        for card in ('shaft-0703', 'upper-0703'):
            section, switches, flags = case(card, False)
            self.assertEqual((section, flags), ('Section_Industrial', '000'))
            self.assertEqual(set(switches), {'GOW3_RETAIN_DESCENT_LEVEL', 'GOW3_RETAIN_TRIPLET_LEVEL'})
        self.assertEqual(case('0703', True)[2], '000')

    def test_shaft_catalog_must_match_count_and_digest(self):
        from deck_ab_controls import check_catalog
        log = ('Shader catalog: preparing 8845 supplied recipes before play\n'
               'Shader catalog: accepted 8845 pipeline recipes, imported 599 blobs;')
        env = dict(KZSF_SHADER_CATALOG_DIR='shader-catalogs/85aafcba6a115685b99d5bff141289a0b22b645b8afe73e6b881dbbdcc023d0c')
        check_catalog(env, log, True, 'warm-0703')
        with self.assertRaises(ValueError):
            check_catalog(env, log, False, 'warm-0703')
        with self.assertRaises(ValueError):
            check_catalog(env, log.replace('8845','8841'), True, 'warm-0703')

    def test_combined_train_case(self):
        from deck_ab_controls import case
        section, switches, expected = case('copy-0402', False)
        self.assertEqual((section, expected), ('Trains','111'))
        self.assertEqual(set(switches), {'KZSF_TIMER_LABEL_LEVEL','GOW3_GUARDED_COPY_LEVEL','GOW3_DIRECT_COPY_LEVEL'})

    def test_only_declared_switches_may_differ(self):
        from deck_ab_controls import case
        for card in (*CASES, *RETENTION, "pool-0302", 'space-0701', 'combined-0402', 'stream-0402', 'triplet-0704', 'reuse-0704', 'courtyard-0401', 'ridge-0602', 'copy-0603', 'exchange-0102', 'compact-0202', 'ring-1001'):
            section, switches, _ = case(card, False)
            point = card[-4:]
            env = dict(KZSF_NATIVE_FRAME_PACING='1', KZSF_INIT_NATIVE_LOCK='1', GOW3_BENCH_SURVIVAL='1')
            route = dict(requested_chapter=int(point[:2]), requested_checkpoint=int(point[2:]),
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
            env.update(dict.fromkeys(switches, '1' if card == 'ring-1001' else section))
            if card == 'pool-0302':
                with self.assertRaises(ValueError):
                    controls(m, card, True)
                env['GOW3_STAGING_RESERVE_LAYOUT'] = 'h:16:12,d:16:8,h:24:4,d:24:4'
            self.assertEqual(a, controls(m, card, True))
            env['GOW3_FPS_LIMIT'] = '30'
            self.assertNotEqual(a, controls(m, card, True))
            m['level_asset_identity'] = ['epilogue']
            with self.assertRaises(ValueError):
                controls(m, card, True)
