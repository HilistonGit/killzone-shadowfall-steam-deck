from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from deck_survey_pair import FIELDS, paired


class Controls(unittest.TestCase):
    def test_require_matched_runs(self):
        a = dict.fromkeys(FIELDS, 'same')
        a.update(build_sha256='a', overrides={'KZSF_COURTYARD_PROFILE':'auto'})
        b = dict(a, build_sha256='b')
        paired(a,b)
        with self.assertRaises(ValueError):
            paired(a,a)
        for key in FIELDS:
            with self.assertRaises(ValueError):
                paired(a,{**b,key:'other'})
            with self.assertRaises(ValueError):
                paired(a,{k:v for k,v in b.items() if k != key})
        with self.assertRaises(ValueError):
            paired(dict(a,overrides={}),dict(b,overrides={}))
