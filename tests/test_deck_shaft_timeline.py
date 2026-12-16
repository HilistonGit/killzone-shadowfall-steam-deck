import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_shaft_timeline import SHAFT_KEYS, filtered_timelines


class ShaftTimeline(unittest.TestCase):
    def setUp(self):
        self.base = ['LatencyFrame ts_us=2000000 address=1 tick=2',
                     'Pipeline startup: precompiling the cached pipelines before the game']

    def test_isolate_each_pipeline(self):
        def stage(key):
            return f'[compile-stage] kind=pipeline key={key} stage=driver_gpl ms=9.0 end_us=3000000'
        data = filtered_timelines('run', self.base + [stage(k) for k in SHAFT_KEYS[:2]])
        self.assertEqual(len(data), 4)
        for k in SHAFT_KEYS[:2]:
            self.assertEqual(data[k]['source'], self.base + [stage(k)])
        self.assertEqual(data[SHAFT_KEYS[-1]]['source'], self.base)
        with self.assertRaises(ValueError):
            filtered_timelines('run', self.base + [stage('1'*16)])

    def test_missing_or_duplicate_markers(self):
        for lines in (self.base[1:], self.base[:1], self.base + self.base[:1]):
            with self.assertRaises(ValueError):
                filtered_timelines('run', lines)


    def test_maintenance_keys_are_separate(self):
        from deck_ab_report import MAINTENANCE_KEYS
        run = 'coverage-1216-070120-0704-warm-2b'
        stage = f'[compile-stage] kind=pipeline key={MAINTENANCE_KEYS[0]} stage=driver_gpl ms=9.0 end_us=3000000'
        data = filtered_timelines(run, self.base + [stage])
        self.assertEqual(set(data), set(MAINTENANCE_KEYS))
        self.assertEqual(data[MAINTENANCE_KEYS[0]]['source'][-1], stage)
        with self.assertRaises(ValueError):
            filtered_timelines(run, self.base + [stage.replace(MAINTENANCE_KEYS[0], SHAFT_KEYS[0])])

    def test_prologue_uses_three_distinct_keys(self):
        from deck_ab_report import PROLOGUE_KEYS
        run = 'coverage-1216-070120-0102-prologue-3b'
        data = filtered_timelines(run, self.base)
        self.assertEqual(len(data), 3)
        self.assertEqual(set(data), set(PROLOGUE_KEYS))
        self.assertTrue(all(v['source'] == self.base for v in data.values()))

    def test_staging_experiments_track_their_own_section(self):
        from deck_ab_report import MAINTENANCE_KEYS, PROLOGUE_KEYS
        for label, keys in [('0102-exchange', PROLOGUE_KEYS),
                            ('0704-triplet', MAINTENANCE_KEYS),
                            ('0704-reuse', MAINTENANCE_KEYS)]:
            run = f'platform-1216-112021-1-{label}-3b'
            self.assertEqual(set(filtered_timelines(run, self.base)), set(keys))

    def test_maintenance_single_key_delta(self):
        from deck_ab_report import CATALOG_TARGETS
        from deck_ab_controls import check_catalog
        card = 'residual-0704'
        data = filtered_timelines('platform-1216-134502-0704-residual-2b', self.base)
        self.assertEqual(list(data), [CATALOG_TARGETS[card]])
        env = dict(KZSF_SHADER_CATALOG_DIR='shader-catalogs/83fc788efe56ea83a02b9dd9e3ffda9d2bfa71494b0cc186d5dd163353580567')
        log = ('Shader catalog: preparing 8683 supplied recipes before play\n'
               'Shader catalog: accepted 8683 pipeline recipes, imported 3 blobs; coverage=partial\n')
        check_catalog(env, log, True, card)
        with self.assertRaises(ValueError):
            check_catalog(env, log, False, card)
        with self.assertRaises(ValueError):
            check_catalog(env, log.replace('8683','8682'), True, card)

    def test_verified_survey_keys(self):
        from deck_shaft_timeline import pipeline_keys
        for card,key in [('0905','a765f4ed761a406a'),('0603','7f7bb09dd2a47932'),
                         ('0604','789a03c6d9282c6e'),('0203','ec277a7ee3ac9b15')]:
            self.assertEqual(pipeline_keys('priority-1216-114320-1-'+card),(key,))
        with self.assertRaises(ValueError):
            pipeline_keys('priority-1216-114320-0902')

    def test_isolated_roof_pipeline(self):
        from deck_ab_report import CATALOG_TARGETS
        from deck_ab_controls import check_catalog
        log = ('Shader catalog: preparing 8675 supplied recipes before play\n'
               'Shader catalog: accepted 8675 pipeline recipes, imported 3 blobs; coverage=partial\n')
        env = dict(KZSF_SHADER_CATALOG_DIR='shader-catalogs/1b94de137aec1cc6f485f4e9be018d588cb121ad649e702dcc0315ba09c9a6fc')
        check_catalog(env, log, True, '0603')
        with self.assertRaises(ValueError):
            check_catalog(env, log, False, '0603')
        self.assertEqual(list(filtered_timelines('coverage-1216-070120-0603-roof-2b', self.base)),
                         [CATALOG_TARGETS['catalog-0603']])

    def test_streets_is_not_rooftops(self):
        from deck_ab_report import CATALOG_TARGETS
        run = 'platform-1216-134502-0604-streets-2b'
        self.assertEqual(list(filtered_timelines(run, self.base)), [CATALOG_TARGETS['catalog-0604']])
        with self.assertRaises(ValueError):
            filtered_timelines(run, self.base + ['[compile-stage] kind=pipeline key=7f7bb09dd2a47932 stage=driver_gpl ms=1.0 end_us=3000000'])
