import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from deck_arena_report import arena_rows


class Arena(unittest.TestCase):
    stats = 'VRAM: device usage 7483 MiB; 1180 images 2595 MiB; buffer arena 1229 MiB (+0 MiB in system memory)'
    backing = 'VRAM: read-only sparse backing by shader: d1c4ffa0877dbef0:954576 KiB'

    def test_scope(self):
        rows = arena_rows([(5,self.stats),(6,self.backing),(15,self.stats),(15,self.backing)])
        self.assertIsNone(rows[0]['stream_copy_kib'])
        self.assertEqual(rows[1]['stream_copy_kib'],954576)
        self.assertEqual(rows[1]['arena_mib'],1229)

    def test_missing_not_zero(self):
        row, = arena_rows([(10,self.stats),(10,self.backing.replace('d1c4','1234'))])
        self.assertIsNone(row['stream_copy_kib'])

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            arena_rows([(10,self.stats),(10,self.backing),(10,self.backing)])

