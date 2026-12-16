import struct
import unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from deck_meta_compare import canonical_graphics_meta as normalize


class GraphicsMeta(unittest.TestCase):
    def setUp(self):
        self.pos = 501
        self.raw = bytearray(self.pos+6376+16+24+3)
        struct.pack_into('<II',self.raw,0,7,8)
        struct.pack_into('<Q',self.raw,316,128)
        self.raw[324:452] = b'0'*128
        struct.pack_into('<Q',self.raw,492,1)
        struct.pack_into('<Q',self.raw,self.pos+1600,1)
        struct.pack_into('<Q',self.raw,self.pos+6368,4)
        struct.pack_into('<QQI',self.raw,self.pos+6392,1234,3,4)

    def test_ephemeral(self):
        before = normalize(self.raw)
        for i in [self.pos+40, self.pos+6332, self.pos+6377, self.pos+6392]:
            self.raw[i] = 77
        self.raw[500] = 252
        self.assertEqual(normalize(self.raw), before)

    def test_preserve_live(self):
        for i in [500, self.pos, self.pos+6336, -1]:
            changed = self.raw.copy()
            changed[i] ^= 1
            self.assertNotEqual(normalize(changed),normalize(self.raw))

    def test_reject(self):
        with self.assertRaises(ValueError):
            normalize(self.raw[:-1])
        self.raw[self.pos+1600] = 41
        with self.assertRaises(ValueError):
            normalize(self.raw)

