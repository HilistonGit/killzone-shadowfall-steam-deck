import sys
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from deck_timer_page import pages, summarize


class TimerPage(unittest.TestCase):
    def test_alignment(self):
        log='TimerPage base=0x1000 size=512 reserved=8192 aligned=1\n'
        self.assertEqual(pages(log,True),{8192})
        for bad in ['',log.replace('1000','1001'),log.replace('8192','4528'),log+'TimerPage truncated']:
            with self.assertRaises(ValueError):
                pages(bad,True)
        self.assertEqual(pages(log.replace('8192','4528'),False),{8192})

    def test_exact(self):
        r=dict(main=True,padded_bytes=64,first_address='0x2000',first_bytes=8,
               address='0x21b0',ranges=1,frame_ms=51,finish_ms=18.1,site='a')
        rows=[r,dict(r,address='0x21af'),dict(r,first_bytes=16),dict(r,ranges=2),
              dict(r,address='0x3000'),dict(r,main=False)]
        result=summarize(rows,{8192})
        self.assertEqual(set(result),{'timer_tail','timer_inside','other','multiple','outside'})
        self.assertEqual(result['timer_tail']['count'],1)
        with self.assertRaises(ValueError):
            summarize([dict(r,ranges=None)],{8192})

