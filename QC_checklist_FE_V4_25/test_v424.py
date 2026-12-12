import unittest
from fe_qc.wall_break_v424 import detect_breaks,filter_scope,recover_benches

def seg(a,b,gray=0,dashed=False):return (a,b,dashed,gray,1)

def fixture(mirror=1):
    points=[(100,0),(100,80),(100+10*mirror,87),(100-10*mirror,101),(100,108),(100,220)]
    return [seg(a,b) for a,b in zip(points,points[1:])]

class WallBreak(unittest.TestCase):
    def test_break_both_orientations(self):
        for m in (-1,1):
            s=fixture(m); b=detect_breaks(s,10);self.assertEqual(len(b),1)
            cleaned,_,_=filter_scope(s,10);self.assertEqual(cleaned,[s[0],s[-1]])
    def test_door_swing_not_break(self):
        s=[seg((0,0),(0,120)),seg((0,0),(80,60)),seg((80,60),(0,120))]
        self.assertEqual(detect_breaks(s,10),[])
    def test_unconnected_zig_not_break(self):
        self.assertEqual(detect_breaks(fixture()[1:-1],10),[])
    def test_reference_requires_break_and_pale_swing(self):
        pale=[seg((20*i,0),(20*i+30,50),.6) for i in range(5)]
        self.assertEqual(filter_scope(pale,10)[0],pale)
        s=fixture();dark=seg((20,0),(20,50))
        cleaned,b,n=filter_scope(s+pale+[dark],10)
        self.assertEqual(n,5);self.assertIn(dark,cleaned);self.assertEqual(len(b),1)
    def test_short_pale_diagonals_do_not_trigger_filter(self):
        pale=[seg((20*i,0),(20*i+5,12),.6) for i in range(10)]
        s=fixture();cleaned,b,n=filter_scope(s+pale,10)
        self.assertEqual(n,0);self.assertTrue(all(q in cleaned for q in pale))
    def test_bench_recovery_without_fe_tags(self):
        l,t,r,b,f=100,100,330,230,270
        s=[seg(a,z) for a,z in [((l,t),(r,t)),((r,t),(r,b)),((r,b),(l,b)),((l,b),(l,t)),((95,85),(335,85)),((130,b),(130,f)),((300,b),(300,f)),((130,f),(300,f))]]
        cells={1:dict(id=1,kind='UNKNOWN',text='PL-C',x0=l,y0=t,x1=r,y1=b)}
        units=[];runs=[]
        self.assertEqual(len(recover_benches(units,runs,cells,s,10,f,[{}],5)),1)
        self.assertEqual(units[0]['kind'],'BENCH');self.assertEqual(len(runs),2)
        self.assertTrue(all(q['eval']['expected_fe']=='REQUIRED' for q in runs))
    def test_no_bench_without_cap_and_base(self):
        c={1:dict(id=1,kind='UNKNOWN',text='PL-C',x0=100,y0=100,x1=330,y1=230)}
        self.assertEqual(recover_benches([],[],c,[],10,270,[{}],5),[])
