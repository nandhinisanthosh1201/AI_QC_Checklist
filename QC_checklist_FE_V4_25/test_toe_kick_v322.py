import unittest
from fe_qc.toe_kick import check
from fe_qc.ocr import Text

class ToeKickTests(unittest.TestCase):
    def fixture(self,left='OPEN',right='OPEN',gray=0,tag=True,notes=(),gap=5,missing=False):
        p=10; floor=400; r=[0,0,600,500]
        us=[dict(cabinet_id='A',kind='CABINET',zone='BASE',bbox_px=[100,60,200,360]),dict(cabinet_id='B',kind='CABINET',zone='BASE',bbox_px=[200,60,300,360])]
        def side(id,side,x,n):
            required='REQUIRED' if n=='OPEN' else 'VERIFY' if n in ('UNKNOWN','CONTINUATION','WALL_CANDIDATE') else 'NOT_REQUIRED'
            return dict(side_id=id+side,cabinet_id=id,cabinet_face=side,edge_x_px=x,neighbor=n,expected_fe=required,actual_fe=tag,status=('PASS' if tag else 'FAIL') if required=='REQUIRED' else 'REVIEW' if required=='VERIFY' else 'PASS')
        ss=[side('A','left',100,left),side('A','right',200,'UNKNOWN'),side('B','left',200,'UNKNOWN'),side('B','right',300,right)]
        cells=[]
        if left=='WALL_CANDIDATE':cells.append(dict(kind='WALL',bbox_px=[50,0,85,400]))
        if right=='WALL_CANDIDATE':cells.append(dict(kind='WALL',bbox_px=[315,0,350,400]))
        e=dict(detail=dict(scale_px_per_in=p,floor_y_px=floor,scale_source='dimension_text',cells=cells),cabinets=us,side_checks=ss)
        l,rr=100+gap,300-gap
        seg=[((l,360),(rr,360),False,gray,1),((l,400),(rr,400),False,gray,1),((l,360),(l,400),False,gray,1),((rr,360),(rr,400),False,gray,1),((100,60),(100,360),False,0,1),((300,60),(300,360),False,0,1)]
        return check(e,seg[4:] if missing else seg,r,notes)
    def test_two_open(self): self.assertEqual([x['status'] for x in self.fixture()[0]],['PASS','PASS'])
    def test_continuation(self): self.assertEqual([(x['side'],x['status']) for x in self.fixture(right='CONTINUATION')[0]],[('left','PASS')])
    def test_two_closed(self): self.assertEqual(self.fixture('WALL_CANDIDATE','WALL_CANDIDATE')[0],[])
    def test_one_closed(self): self.assertEqual([(x['side'],x['status']) for x in self.fixture('WALL_CANDIDATE','OPEN')[0]],[('right','PASS')])
    def test_gray(self): self.assertEqual([x['status'] for x in self.fixture(gray=.6)[0]],['PASS','PASS'])
    def test_by_others_finish(self):
        checks,_=self.fixture(tag=False,notes=[Text('BASE FINISH BY OTHERS',1,130,370,270,385)])
        self.assertEqual([x['fe_status'] for x in checks],['NOT_APPLICABLE']*2); self.assertEqual([x['status'] for x in checks],['PASS']*2)
    def test_nearby_rubber_base_not_associated(self):
        checks,_=self.fixture(tag=False,notes=[Text('RUBBER BASE BY OTHERS',1,0,370,90,385)])
        self.assertEqual([x['status'] for x in checks],['FAIL']*2)
    def test_entire_toe_kick_by_others(self): self.assertEqual(self.fixture(notes=[Text('TOE KICK BY OTHERS',1,130,370,270,385)])[0],[])
    def test_incorrect_gap(self): self.assertEqual([x['gap_status'] for x in self.fixture(gap=0)[0]],['FAIL']*2)
    def test_missing_strip(self):
        checks,_=self.fixture(missing=True)
        self.assertEqual([x['status'] for x in checks],['REVIEW','REVIEW'])
        self.assertTrue(all(x['bbox_px'] is None for x in checks))
    def test_unknown_opposite(self): self.assertEqual([x['status'] for x in self.fixture(right='UNKNOWN')[0]],['PASS','REVIEW'])
if __name__=='__main__': unittest.main()
