import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_grounded_campaign import priority_plan, PRIORITY
from deck_priority_gate import survey_due


class Survey(unittest.TestCase):
    def test_one_wrong_level_retry(self):
        import json, tempfile
        from deck_priority_gate import remaining
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            d = root/'runs'/'p-0402'
            d.mkdir(parents=True)
            plan = dict(runs=[dict(name='p-0402', max_temp=80)], resumed_after_focus=True)
            (root/'p.json').write_text(json.dumps(plan))
            (root/'p.status').write_text('{"exit_code":1}')
            (d/'thermal.jsonl').write_text('{"max_sensor_c":65}')
            (d/'manifest.json').write_text(json.dumps(dict(status='failed',
                error='Timed out waiting for expected level resource identity',
                route=dict(expected_asset_levels=['a']))))
            path = d/'level-identity.json'
            for obs in ([], ['a'], ['a','b']):
                path.write_text(json.dumps(dict(expected=['a'], observed=obs)))
                with self.assertRaises(ValueError):
                    remaining(root,'p','p-1')
            path.write_text(json.dumps(dict(expected=['a'], observed=['b'])))
            result = remaining(root,'p','p-1')
            self.assertEqual(result['runs'][0]['name'],'p-1-0402')
            plan['wrong_level_retries'] = result['wrong_level_retries']
            (root/'p.json').write_text(json.dumps(plan))
            with self.assertRaises(ValueError):
                remaining(root,'p','p-1')

    def test_gate(self):
        self.assertFalse(survey_due(14400, 1, False))
        self.assertFalse(survey_due(60000, 1, True))
        self.assertTrue(survey_due(14401, 1, False))

    def test_one_off_requires_matching_success(self):
        import tempfile, json
        from deck_priority_gate import coverage_ready
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            name = 'priority-1215-224447'
            state = root / 'priority-last.json'
            state.write_text(json.dumps(dict(name=name)))
            self.assertFalse(coverage_ready(root, name))
            (root / (name+'.status')).write_text('{"exit_code":1}')
            self.assertFalse(coverage_ready(root, name))
            state.write_text(json.dumps(dict(name=name+'-1')))
            (root / (name+'-1.status')).write_text('{"exit_code":0}')
            self.assertTrue(coverage_ready(root, name))
            from deck_priority_gate import platform_ready
            coverage = 'coverage-1215-232340'
            self.assertFalse(platform_ready(root, name, coverage))
            (root/(name+'-coverage.json')).write_text(json.dumps(dict(name=coverage+'-1')))
            (root/(coverage+'-1.status')).write_text('{"exit_code":1}')
            self.assertFalse(platform_ready(root, name, coverage))
            (root/(coverage+'-1.status')).write_text('{"exit_code":0}')
            self.assertTrue(platform_ready(root, name, coverage))
            with self.assertRaises(ValueError):
                platform_ready(root, name, coverage+'1')
            with self.assertRaises(ValueError):
                coverage_ready(root, 'priority-1215-224448')

    def test_screenshots_bracket_streaming(self):
        routes, plan = priority_plan('trial', 'build', 'seed', '/bench')
        for point, a, b in [('0306', 68, 71), ('0401', 114, 129)]:
            run = next(r for r in plan['runs'] if r['name'].endswith('-'+point))
            times = routes[run['scenario']]['screenshots_s']
            self.assertEqual(times, sorted(set(times)))
            self.assertFalse(any(a <= t <= b for t in times))
            self.assertTrue(any(a-10 <= t < a for t in times))
            self.assertTrue(any(b < t <= b+5 for t in times))

    def test_batch(self):
        routes, plan = priority_plan('suite', 'build', 'seed', '/bench')
        self.assertTrue(plan['archive_extra_recipes'])
        self.assertTrue(plan['require_catalog_match_for_cleanup'])
        self.assertEqual(len(routes), len(PRIORITY))
        for card, run in zip(PRIORITY, plan['runs'], strict=True):
            self.assertEqual(run['name'], 'suite-' + card.replace('-', ''))
            self.assertIn(run['scenario'], routes)
            self.assertEqual(run['max_temp'], 80)
            self.assertEqual(run['env']['GOW3_BENCH_SURVIVAL'], '1')
            self.assertEqual(run['env']['KZSF_COURTYARD_PROFILE'], 'auto')
            self.assertNotIn('GOW3_DIRECT_COPY_LEVEL', run['env'])
            self.assertNotIn('GOW3_STAGING_RESERVE_LAYOUT', run['env'])
            self.assertEqual(run['cache_seed'], 'seed')

    def test_resume_only_pre_route_focus_failure(self):
        import json
        import tempfile
        from deck_priority_gate import remaining
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as temp:
            bench = Path(temp)
            name = 'priority-123'
            runs = [dict(name=name + '-' + str(i), max_temp=80) for i in range(3)]
            (bench / (name + '.json')).write_text(json.dumps(dict(runs=runs)))
            (bench / (name + '.status')).write_text('{"exit_code":1}')
            for i in range(2):
                folder = bench / 'runs' / runs[i]['name']
                folder.mkdir(parents=True)
                m = dict(status='captured' if not i else 'failed',
                         error='Native game window is not foreground in Gamescope; capture invalid; x')
                (folder / 'manifest.json').write_text(json.dumps(m))
            thermal = folder / 'thermal.jsonl'
            thermal.write_text('{"max_sensor_c":65}')
            rest = remaining(bench, name, name+'-1')
            self.assertEqual([x['name'] for x in rest['runs']], [name+'-1-1', name+'-1-2'])
            retry = name+'-1'
            (bench / (retry+'.json')).write_text(json.dumps(rest))
            (bench / (retry+'.status')).write_text('{"exit_code":1}')
            for run in rest['runs']:
                d = bench / 'runs' / run['name']
                d.mkdir()
                (d/'manifest.json').write_text(json.dumps(m))
                (d/'thermal.jsonl').write_text('{"max_sensor_c":65}')
            with self.assertRaisesRegex(ValueError, 'same card'):
                remaining(bench, retry, retry+'-1')
            (bench/'runs'/rest['runs'][0]['name']/'manifest.json').write_text('{"status":"captured"}')
            self.assertEqual(len(remaining(bench, retry, retry+'-1')['runs']), 1)
            thermal.write_text('{"max_sensor_c":NaN}')
            with self.assertRaises(ValueError):
                remaining(bench, name, retry)
            thermal.write_text('{"max_sensor_c":80}')
            with self.assertRaises(ValueError):
                remaining(bench, name, name+'-1')
            thermal.write_text('{"max_sensor_c":62}')
            (folder / 'route-000.png').touch()
            with self.assertRaises(ValueError):
                remaining(bench, name, name+'-1')

    def test_long_intro(self):
        from deck_grounded_campaign import intro_preload
        for chapter in (4, 5):
            sa, a = intro_preload('same', 'build', 'seed', chapter)
            sb, b = intro_preload('same', 'build', 'seed', chapter, extended=True)
            self.assertEqual(sa, sb)
            self.assertEqual(a['env'].pop('GOW3_TEXTURE_PRELOAD_TTL_SECONDS'), '30')
            self.assertEqual(b['env'].pop('GOW3_TEXTURE_PRELOAD_TTL_SECONDS'), '90')
            self.assertEqual(a, b)
            self.assertNotIn('GOW3_STAGING_RESERVE_LAYOUT', a['env'])

    def test_forest_only_changes_labels(self):
        from deck_grounded_campaign import scoped_labels
        sa, a = scoped_labels('same', 'build', 'seed')
        sb, b = scoped_labels('same', 'build', 'seed', enabled=True)
        self.assertEqual(sa, sb)
        self.assertEqual(sa['requested_checkpoint'], 3)
        key = 'KZSF_TIMER_LABEL_LEVEL'
        self.assertEqual(b['env'].pop(key), a['env'].pop(key) + ',Section_01')
        self.assertNotIn('Section_01', b['env']['GOW3_DIRECT_COPY_LEVEL'])
        self.assertEqual(a, b)

    def test_isolated_ring_comparison(self):
        from deck_grounded_campaign import label_comparison
        scene, a = label_comparison('same', 'build', 'seed', 'labels')
        other, b = label_comparison('same', 'build', 'seed', 'retry')
        self.assertEqual(scene, other)
        self.assertEqual(b['env'].pop('GOW3_RETRY_RING_LEVEL'), 'Section_01')
        self.assertEqual(a, b)
        self.assertEqual(len([s for s in scene['capture'] if s['at_s'] > 100]), 6)
        for before, after in zip(scene['capture'], scene['capture'][1:]):
            self.assertLessEqual(before['at_s'] + before['seconds'], after['at_s'])

    def test_scoped_labels(self):
        from deck_grounded_campaign import label_comparison, LABEL_CARDS
        for card, label in LABEL_CARDS.items():
            scene, run = label_comparison('same', 'build', 'seed', 'labels', card)
            self.assertEqual((scene['requested_chapter'], scene['requested_checkpoint']), card)
            self.assertEqual(run['env']['KZSF_TIMER_LABEL_LEVEL'].split(',')[-1], label)
            self.assertNotIn(label, run['env']['GOW3_GUARDED_COPY_LEVEL'])
