from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from deck_grain_timeline import analyze


class Grain(unittest.TestCase):
    bind = 'GrainLut 100 bind 2000 512 000000000000001a 13 128 11\n'
    upload = 'GrainLut 120 upload 2000 512 000000000000001a 0 0 12\n'
    draw = 'GrainDraw 130 b2442128 2300 8 0 12\n'
    end = 'GrainDraw 140 f6e9c7fe 3000 7 0 12\n'

    def test_snapshot(self):
        for log,result in [(self.bind+self.upload,'same'),
                           (self.bind+self.upload.replace('1a','1b'),'different'),
                           (self.bind+self.upload.replace('2000','2001'),'unknown'),
                           (self.bind.replace('512','-1')+self.upload,'unreadable'),
                           (self.bind*2,'ambiguous')]:
            row = analyze(log+self.draw+self.end,100)[0]['producers'][0]
            self.assertTrue(row['alpha'])
            self.assertEqual(row['comparison'],result)

    def test_no_carry(self):
        r = analyze(self.bind+self.end+self.draw.replace('130','150')+
                    self.end.replace('140','160'),0)
        self.assertEqual(r[0]['unpaired_binds'],1)
        self.assertEqual(r[1]['producers'][0]['binds'],0)
        with self.assertRaises(ValueError):
            analyze(self.draw,0)

