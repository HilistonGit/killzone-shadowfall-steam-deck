from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_ab_report import reclaimable_context


class KernelMemory(unittest.TestCase):
    def test_missing_is_unknown(self):
        self.assertIsNone(reclaimable_context([{}, {'system_memory_kib': None}]))

    def test_peak_preserves_baseline(self):
        series = [dict(elapsed_s=i,system_memory_kib={'SReclaimable': mib*1024})
                  for i,mib in enumerate([732,2864,2852])]
        self.assertEqual(reclaimable_context(series), dict(samples=3,first_mib=732,
                         last_mib=2852,peak_mib=2864,peak_s=1,rise_from_start_mib=2132))
