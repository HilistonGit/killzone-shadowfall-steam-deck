import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from deck_repeat_pipelines import overlaps


class Repeat(unittest.TestCase):
    def events(self, shots=(), start=0, flips=(0,60000,130000,160000)):
        line = '[compile-stage] kind=pipeline key=ec277a7ee3ac9b15 stage=driver_gpl ms=17.500 end_us=70000'
        return list(overlaps(flips,line,start,160000,shots))

    def test_split(self):
        self.assertEqual([x[3] for x in self.events()], [7.5,10])

    def test_shot_and_boundary(self):
        self.assertEqual(self.events([(60000,65000)],1),[])
        self.assertEqual(len(self.events([(0,60000)])),1)

    def test_bad_clock(self):
        with self.assertRaises(ValueError):
            self.events(flips=(0,0))

