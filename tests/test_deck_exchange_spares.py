from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from deck_ab_controls import exchange_spares


class Exchange(unittest.TestCase):
    def test_spare_claims(self):
        log = """Exchange spare: start type=1 frame=6500
Exchange spare: start type=0 frame=6530
Exchange spare: claim type=1 frame=7870 size=22374400 remaining=0
Exchange spare: claim type=0 frame=7870 size=22374400 remaining=0
"""
        exchange_spares(log,True)
        exchange_spares('',False)
        with self.assertRaises(ValueError):
            exchange_spares(log,False)
        for bad in ['',log*2,log.replace('6530','6501'),log.replace('remaining=0','remaining=1'),
                    log.replace('22374400','22370816'), log.replace('7870','6400')]:
            with self.assertRaises(ValueError):
                exchange_spares(bad,True)

