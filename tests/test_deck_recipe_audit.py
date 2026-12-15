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
