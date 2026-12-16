import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import deck_select_build as selector


class Selection(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.old, self.new = [hashlib.sha256(b).hexdigest() for b in (b'a', b'b')]
        for digest, data in zip((self.old, self.new), (b'a', b'b')):
            folder = self.root/'builds'/digest
            (folder/'squashfs-root').mkdir(parents=True)
            (folder/'source.sha256').write_text(digest)
            for name in ('game.AppImage', 'squashfs-root/AppRun'):
                (folder/name).write_bytes(data)
                (folder/name).chmod(0o755)
        self.files = [self.root/name for name in ('native-display-build.sha256','player-build.sha256')]
        for p in self.files:
            p.write_text(self.old)

    def test_roundtrip(self):
        selector.select(self.root, self.old, self.new)
        self.assertTrue(all(p.read_text() == self.old for p in self.files))
        for old, new in ((self.old, self.new), (self.new, self.old)):
            selector.select(self.root, old, new, True)
            self.assertTrue(all(p.read_text().strip() == new for p in self.files))

    def test_recover(self):
        original = selector.replace
        def fail_second(p, data):
            if p == self.files[1]:
                raise OSError('injected')
            original(p, data)
        with patch.object(selector, 'replace', fail_second), self.assertRaises(OSError):
            selector.select(self.root, self.old, self.new, True)
        self.assertTrue(all(p.read_text() == self.old for p in self.files))

    def test_bad_image(self):
        (self.root/'builds'/self.new/'game.AppImage').write_bytes(b'bad')
        with self.assertRaises(ValueError):
            selector.select(self.root, self.old, self.new, True)
        self.assertTrue(all(p.read_text() == self.old for p in self.files))
