import sys
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'uygulama'))
from AltyaziZamanIndeksi import CueTimeline


class CueTimelineTests(unittest.TestCase):
    def test_index_matches_linear_lookup_with_overlaps_and_unsorted_input(self):
        cues=[dict(start=500,end=2200,text='late'),dict(start=0,end=1000,text='first'),
              dict(start=800,end=1600,text='overlap'),dict(start=2200,end=2500,text='next')]
        timeline=CueTimeline(cues)
        for position in range(0,2700,50):
            expected=[(i,c) for i,c in enumerate(cues) if c['start']<=position<c['end']]
            self.assertEqual(timeline.active(position),expected)

    def test_large_timeline_keeps_query_result_small(self):
        cues=[dict(start=i*1000,end=i*1000+500,text=str(i)) for i in range(10000)]
        timeline=CueTimeline(cues)
        self.assertEqual(timeline.active(9_999_250),[(9999,cues[-1])])
        self.assertEqual(timeline.active(9_999_750),[])


if __name__=='__main__':unittest.main()
