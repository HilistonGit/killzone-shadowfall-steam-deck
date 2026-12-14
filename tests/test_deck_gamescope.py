from pathlib import Path
import sys,tempfile,unittest
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from deck_gamescope import GamescopeCapture

class GamescopeTests(unittest.TestCase):
    def test_restore_configuration_even_if_service_restart_fails(self):
        root=Path(__file__).resolve().parents[1]/'work/benchmark-tests'
        with tempfile.TemporaryDirectory(dir=root) as d:
            capture=GamescopeCapture(d,{},30)
            capture.config=Path(d)/'config';capture.config.write_bytes(b'changed')
            capture.original=b'original\n';capture.old_limit=90;capture.restarted=True
            capture.set_limit=Mock()
            with patch('deck_gamescope.subprocess.run', side_effect=RuntimeError('restart failed')):
                with self.assertRaises(RuntimeError):capture.close()
            self.assertEqual(capture.config.read_bytes(),b'original\n')
            capture.set_limit.assert_called_once_with(90)
    def test_restore_configuration_even_if_limit_restore_fails(self):
        root=Path(__file__).resolve().parents[1]/'work/benchmark-tests'
        with tempfile.TemporaryDirectory(dir=root) as d:
            capture=GamescopeCapture(d,{},30)
            capture.config=Path(d)/'config';capture.config.write_bytes(b'changed')
            capture.original=b'original';capture.old_limit=90
            capture.set_limit=Mock(side_effect=RuntimeError('xprop failed'))
            with self.assertRaises(RuntimeError):capture.close()
            self.assertEqual(capture.config.read_bytes(),b'original')
    def test_unstarted_capture_closes(self):
        GamescopeCapture('.',{}).close()
