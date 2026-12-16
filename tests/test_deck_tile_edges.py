from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from deck_tile_edges import channels, orientations, scores
import numpy as np


class TileProbe(unittest.TestCase):
    def test_channels(self):
        bc = 'TileBC1Green slot=7 signs='+'a'*256
        rgba = 'TileEdges slot=2 signs='+'f'*1024
        self.assertEqual([x[1] for x in channels(bc+'\n'+rgba)], [1,0,1,2,3])
        for bad in (bc[:-1], rgba+'0', bc[:-1]+'x'):
            with self.assertRaises(ValueError):
                list(channels(bad))

    def test_wrapped_translation(self):
        a = np.random.default_rng(42).integers(0,2,(32,32),dtype=np.uint8)
        signs = np.packbits(a).tobytes().hex()
        variants = list(orientations(signs))
        self.assertEqual(len(set(x[2] for x in variants)),8)
        tile = np.zeros((128,128))
        tile[:32,:32] = a
        self.assertGreater(scores(variants[0][2], [np.roll(tile,(-9,-16),axis=(0,1))])[0],.99)
        self.assertIsNone(scores('0'*256,[tile]))
