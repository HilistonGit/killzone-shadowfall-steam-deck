from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from deck_fault_sites import parse


class FaultSites(unittest.TestCase):
    def test_map_and_time(self):
        maps = ('1000-3000 rw-p 000000 00:00 0\n'
                '5000-7000 r-xp 001000 00:00 1 /lib/libgow3gpu.so\n'
                '9000-a000 r-xp 002000 00:00 2 /lib/libc.so.6')
        trace = ('  43 112.560001:      1abc [unknown] ([unknown])\n'
                 '\t  9010 memset (/lib/libc.so.6)\n\t  51a0 upload (/lib/libgow3gpu.so)\n\n'
                 '  43 116.561001:      2abc [unknown] ([unknown])\n\t  51a0 upload (/lib/libgow3gpu.so)\n')
        report = parse(maps,trace,100,12,15,{43:'gow3:DrawRec'})
        self.assertEqual(report['records'],2)
        self.assertEqual(report['groups'],[(('gow3:DrawRec','anonymous','libc.so.6','0x2010','0x11a0'),1)])

    def test_missing_trace(self):
        with self.assertRaises(ValueError):
            parse('','',100,12,15,{})
