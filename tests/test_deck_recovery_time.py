import os
from pathlib import Path
import tempfile
import unittest
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from deck_priority_gate import recent_failure


class Recovery(unittest.TestCase):
    def test_failure_age(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t)/'suite.status'
            self.assertFalse(recent_failure(p,10000))
            p.write_text('{"exit_code":1}')
            os.utime(p,(10000,10000))
            self.assertTrue(recent_failure(p,17200))
            self.assertFalse(recent_failure(p,17201))
            self.assertFalse(recent_failure(p,9999))
