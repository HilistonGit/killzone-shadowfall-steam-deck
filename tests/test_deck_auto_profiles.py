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
