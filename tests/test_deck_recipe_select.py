import sys
import unittest
import struct
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_recipe_select import dependencies


class Select(unittest.TestCase):
    def test_exact_program_and_metadata(self):
        seed = 0xabcdef03
        stage = seed ^ (11 + 0x9e3779b9 + (seed << 12) + (seed >> 4))
        key = 'g_0x0000000000000001.key'
        meta = f'0x{stage:016x}.meta'
        binary = f'0x{seed:016x}_11.spv'
        data = {key: struct.pack('<IIQ', 5, 0, stage).ljust(1600, b'\0'),
                meta: struct.pack('<IIQQQ', 7, 8, stage, 11, seed),
                binary: bytes.fromhex('03022307'), 'unrelated.meta': b'',
                f'0x{seed:016x}_12.spv': b''}
        self.assertEqual(dependencies(key, data, data.__getitem__), {key, meta, binary})
        for bad in (key, meta, binary):
            with self.assertRaises(ValueError):
                dependencies(key, data, lambda n: b'' if n == bad else data[n])
        del data[binary]
        with self.assertRaises(ValueError):
            dependencies(key, data, data.__getitem__)
