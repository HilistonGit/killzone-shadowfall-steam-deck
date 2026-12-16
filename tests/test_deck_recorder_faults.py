from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from deck_recorder_faults import target


class RecorderFaults(unittest.TestCase):
    def test_only_automatic_diagnostic(self):
        manifest = dict(status='starting',interactive=False,profile='cpu',
                        build_sha256='a'*64,temperature_limit_c=80,resolution='720p',
                        overrides={'GOW3_BENCH_SURVIVAL':'1'},
                        route=dict(requested_chapter=7,requested_checkpoint=1,
                                   settings=dict(lod_distance='50')))
        def check(**updates):
            return target(dict(manifest,**updates),'a'*64,'0701')
        self.assertTrue(check())
        for update in (dict(interactive=True),dict(profile='none'),dict(status='captured'),
                       dict(temperature_limit_c=85),dict(build_sha256='b'*64),dict(overrides={}),
                       dict(route=dict(manifest['route'],requested_chapter=4)),
                       dict(route=dict(manifest['route'],settings={'lod_distance':'100'}))):
            self.assertFalse(check(**update))
