import unittest
from copy import deepcopy
from fe_qc.end_v24 import wall_candidates, consolidate

P=10

def run(cid, y0, y1, x=100, side='left', cell=1, kind='OPEN'):
    return dict(cabinet_id=cid, side=side, edge_x=x, y0=y0, y1=y1, zone='MID', cells=[cell], rows=[(x,y,kind,None) for y in range(y0,y1+1)])

def fixture():
    wall=dict(id=10,kind='WALL',text='',x0=30,x1=90,y0=0,y1=1000,h_in=100,w_in=6)
    strip=dict(x0=90,x1=100,y0=200,y1=800,grey=False)
    return {10:wall},[strip]

class TestV24(unittest.TestCase):
    def test_wall_candidate_is_not_confirmed_wall(self):
        c,s=fixture();r=run('A',300,500);wall_candidates([r],c,s,P,1000)
        self.assertEqual({v[2] for v in r['rows']},{'UNKNOWN'});self.assertEqual(r['wall_candidate']['cell_id'],10)
    def test_gap_or_absent_scribe_not_wall(self):
        for change in ('gap','strip','short','label'):
            c,s=fixture();r=run('A',300,500)
            if change=='gap':c[10]['x1']=60
            elif change=='strip':s=[]
            elif change=='short':c[10]['y1']=600
            else:c[10]['text']='WALL FINISH'
            wall_candidates([r],c,s,P,1000);self.assertNotIn('wall_candidate',r);self.assertEqual(r['rows'][0][2],'OPEN')
    def test_equipment_not_overridden(self):
        c,s=fixture();r=run('A',300,500,kind='EQUIPMENT_REMOVABLE');wall_candidates([r],c,s,P,1000);self.assertNotIn('wall_candidate',r)
    def test_group_only_compatible_contiguous_ends(self):
        _,s=fixture();units=[dict(cabinet_id='A',x0=100,x1=220),dict(cabinet_id='B',x0=100,x1=220)]
        c={1:dict(kind='CABINET',w_in=12,h_in=12),2:dict(kind='CABINET',w_in=12,h_in=12)}
        a,b=run('A',300,419),run('B',425,544,cell=2)
        out=consolidate(deepcopy([a,b]),units,c,s,P);self.assertEqual(len(out),1);self.assertEqual(out[0]['cabinet_ids'],['A','B'])
        for change in ('profile','strip','gap','neighbor'):
            cc,ss,bb=deepcopy(c),deepcopy(s),deepcopy(b)
            if change=='profile':cc[2]['h_in']=24
            elif change=='strip':ss=[]
            elif change=='gap':bb['y0']=460
            else:bb['rows'][0]=(100,425,'UNKNOWN',None)
            self.assertEqual(len(consolidate(deepcopy([a,bb]),units,cc,ss,P)),2)

if __name__=='__main__':unittest.main()
