import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_priority_gate import remaining
from deck_bench import start_temperature


class Cooling(unittest.TestCase):
    def test_limit_is_not_relaxed(self):
        with patch('deck_bench.temperature', side_effect=[66, 65, None, 80, 66]), patch('deck_bench.time.sleep') as wait:
            self.assertEqual(start_temperature(65, cooldown=True), 65)
            wait.assert_called_once_with(5)
            for cooldown in (True, True, False):
                with self.assertRaises(ValueError):
                    start_temperature(65, cooldown=cooldown)

    def test_retry_only_before_launch(self):
        with tempfile.TemporaryDirectory() as root:
            b = Path(root)
            r = dict(name='job-0803', start_temp=65, max_temp=80)
            (b/'job.status').write_text('{"exit_code":1}')
            (b/'job.json').write_text(json.dumps(dict(runs=[r])))
            log = "ValueError: Deck not ready: 66.0 C; start requires <= 65.0 C\ndeck_bench.py', 'job-0803', '--root'"
            (b/'job.log').write_text(log)
            self.assertEqual(remaining(b,'job','job-1')['runs'][0]['name'], 'job-1-0803')
            for invalid in (log.replace('66.0','80.0'), log.replace('0803','0804'), ''):
                (b/'job.log').write_text(invalid)
                with self.assertRaises(ValueError):
                    remaining(b,'job','job-1')
