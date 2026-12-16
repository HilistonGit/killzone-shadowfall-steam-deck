import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_auto_profiles import audit_events


def history(*states):
    rows = []
    for name, flags in states:
        for line in (f'SectionProfile: name={name} timer_labels={flags[0]} guarded_copy={flags[1]} direct_copy={flags[2]}',
                     f'BenchSection: object={int(bool(name))} accessor_image_offset=0 name={name}'):
            rows.append(dict(source='errors.log', phase='capture', offset=len(rows), event=line))
    return rows


class Profiles(unittest.TestCase):
    def test_scoped_copy_and_reset(self):
        rows = history(('', '000'), ('Tower','111'), ('','000'), ('Section_01','100'), ('Trains','000'))
        self.assertEqual(audit_events(rows), ['', 'Tower', '', 'Section_01', 'Trains'])
        for bad in (rows[:-1], rows[2:], rows[:2], rows[::-1], rows + rows,
                    history(('', '000'), ('Tower','111'), ('Trains','111')),
                    history(('', '000'), ('Tower','000'))):
            with self.assertRaises(ValueError):
                audit_events(bad)

    def test_episode_asset_proof_precedes_live_transition(self):
        from deck_auto_profiles import check_scope
        for epi in (False, True):
            rows = history(('', '000'), ('Section_01','111' if epi else '100'))
            for hit in rows[:2]:
                hit['phase'] = 'setup'
            scope = f'EpisodeScope: name=Section_01 evidence={3 if epi else 0} active={int(epi)}'
            lines = [r['event'] for r in rows[2:]]
            log = '\n'.join([scope, *lines])
            check_scope(rows, log, epi)
            resets = history(('', '000'), ('', '000'), ('Section_01', '111' if epi else '100'))
            for hit in resets[:4]:
                hit['phase'] = 'setup'
            check_scope(resets, log, epi)
            other = history(('', '000'), ('Tower', '111'), ('Section_01', '111' if epi else '100'))
            for hit in other[:4]:
                hit['phase'] = 'setup'
            with self.assertRaises(ValueError):
                check_scope(other, log, epi)
            for bad in (lines, [*lines,scope], [scope,scope,*lines]):
                with self.assertRaises(ValueError):
                    check_scope(rows, '\n'.join(bad), epi)
            with self.assertRaises(ValueError):
                check_scope(rows, log, not epi)

    def test_packaged_scope_rejects_forced_copy(self):
        import json
        from tempfile import TemporaryDirectory
        from deck_auto_profiles import audit_scope
        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            env = dict(KZSF_COURTYARD_PROFILE='auto', KZSF_BENCH_SECTION_TRACE='1')
            m = dict(overrides=env, status='captured', flight_verified=True, build_sha256='build',
                     level_asset_identity=['epilogue'], route=dict(requested_chapter=10, requested_checkpoint=1))
            rows = history(('', '000'), ('Section_01', '111'))
            for hit in rows[:2]:
                hit['phase'] = 'setup'
            (d/'section-events.json').write_text(json.dumps(rows))
            (d/'capture-errors.log').write_text('\n'.join([
                'EpisodeScope: name=Section_01 evidence=3 active=1', *[r['event'] for r in rows[2:]]]))
            for value in (None, '0', '1'):
                if value is not None:
                    env['GOW3_EPILOGUE_COPY'] = value
                (d/'manifest.json').write_text(json.dumps(m))
                for packaged in (True, False):
                    if (value is None if packaged else value == '1'):
                        self.assertEqual(audit_scope(d, 'build', True, packaged=packaged), 'epilogue')
                    else:
                        with self.assertRaises(ValueError):
                            audit_scope(d, 'build', True, packaged=packaged)
