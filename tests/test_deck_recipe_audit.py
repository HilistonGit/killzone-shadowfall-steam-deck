import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_recipe_audit import audit


class RecipeAudit(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / 'catalog.json').write_text(json.dumps(
            dict(pipeline_key_version=5, shader_binary_version=8, files=[])))

    def fixture(self, name, key='g_0x1234.key', data=struct.pack('<I', 5)):
        folder = self.root / name
        folder.mkdir()
        (folder / 'manifest.json').write_text('{"status":"captured"}')
        with zipfile.ZipFile(folder / 'snapshot-new.zip', 'x') as out:
            out.writestr(key, data)
        return folder

    def test_duplicates_and_conflicts(self):
        a, b = self.fixture('one'), self.fixture('two')
        self.assertEqual(audit(self.root, [a, b])['new_keys'], 1)
        c = self.fixture('three', data=struct.pack('<II', 5, 1))
        with self.assertRaises(ValueError):
            audit(self.root, [a, c])

    def test_bad_path_and_versions(self):
        for folder in (self.fixture('one', '../bad.key'), self.fixture('two', data=b'junk'),
                       self.fixture('three', '0x123.spv', b'junk')):
            with self.assertRaises(ValueError):
                audit(self.root, [folder])

    def test_candidate_delta_leaves_base_unchanged(self):
        from deck_recipe_audit import candidate_delta
        import hashlib
        idx = b'KZSF_CATALOG 1 CUSA00190 5 8 0 partial-observed-recipes\n'
        (self.root / 'catalog.index').write_bytes(idx)
        manifest = self.root / 'catalog.json'
        data = json.loads(manifest.read_text())
        data.update(game_serial='CUSA00190', pipeline_count=0, coverage='partial-observed-recipes')
        manifest.write_text(json.dumps(data))
        candidate = self.root / 'candidate'
        digest = candidate_delta(self.root, [self.fixture('one'), self.fixture('two')], candidate)
        self.assertEqual((self.root / 'catalog.index').read_bytes(), idx)
        self.assertEqual(digest, hashlib.sha256((candidate / 'catalog.index').read_bytes()).hexdigest())
        self.assertEqual(json.loads((candidate / 'catalog.json').read_text())['pipeline_count'], 1)

        from deck_recipe_audit import extend_delta
        ok = self.fixture('good', 'g_0xabcd.key')
        conflict = self.fixture('bad', data=struct.pack('<II', 5, 1))
        output = self.root / 'extended'
        for folder in (ok, conflict):
            (folder/'manifest.json').write_text(json.dumps(dict(
                status='captured', overrides={'KZSF_SHADER_CATALOG_DIR': '/bench/'+digest})))
        result = extend_delta(self.root, candidate, self.root, [ok, conflict], output)
        self.assertEqual(result['accepted'], ['good'])
        self.assertEqual(result['rejected'], {'bad': ['g_0x1234.key']})
        self.assertEqual(json.loads((output/'catalog.json').read_text())['pipeline_count'], 2)
        (candidate/'g_0x1234.key').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'Parent archive mismatch'):
            extend_delta(self.root, candidate, self.root, [ok], self.root/'invalid')
