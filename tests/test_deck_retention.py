import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import deck_retention as retention


class RetentionTests(unittest.TestCase):
    def setUp(self):
        scratch = Path(__file__).resolve().parents[1] / 'work/benchmark-tests'
        scratch.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.run = self.root / 'suite/run'
        self.run.mkdir(parents=True)
        (self.run / 'manifest.json').write_text('{"status":"captured"}')
        (self.run / 'trace.tracy').write_bytes(b'payload')

    def test_unreviewed_and_referenced_runs_survive(self):
        self.assertEqual(retention.sweep(self.root, True), [])
        retention.mark(self.root, self.run, 'superseded')
        marker = self.run / 'retention.json'
        value = json.loads(marker.read_text())
        value['references'] = ['current-AB']
        marker.write_text(json.dumps(value))
        self.assertEqual(retention.sweep(self.root, True), [])
        self.assertTrue((self.run / 'trace.tracy').exists())

    def test_processed_payload_only_deleted_and_audited(self):
        retention.mark(self.root, self.run, 'reviewed failed experiment')
        retention.sweep(self.root)
        self.assertTrue((self.run / 'trace.tracy').exists())
        report = retention.sweep(self.root, True)
        self.assertEqual(report[0]['bytes'], 7)
        self.assertFalse((self.run / 'trace.tracy').exists())
        self.assertTrue((self.run / 'manifest.json').exists())
        self.assertTrue((self.run / 'cleanup.json').exists())
        self.assertEqual(retention.sweep(self.root, True), [])

    def test_active_and_outside_paths_rejected(self):
        (self.run / 'manifest.json').write_text('{"status":"starting"}')
        with self.assertRaises(ValueError):
            retention.mark(self.root, self.run, 'unsafe')
        with self.assertRaises(ValueError):
            retention.checked(self.root, self.root.parent)

    def test_comparison_pin_survives_processing(self):
        retention.pin(self.run, 'comparison.json')
        retention.mark(self.root, self.run, 'analysis complete')
        self.assertEqual(retention.sweep(self.root, True), [])
        self.assertTrue((self.run / 'trace.tracy').exists())


if __name__ == '__main__':
    unittest.main()
