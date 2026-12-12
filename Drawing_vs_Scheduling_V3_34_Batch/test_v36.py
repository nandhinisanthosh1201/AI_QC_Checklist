"""Regression tests for DGS nonuniform shapes and shared schedule scope."""
import numpy as np
from shape_tags import signature,classify
from phase3_validation import validate
from test_v35 import page,view,tag,ref,data
from phase2_drawing_extractor import REF
# Actual DGS shape proportions, synthetic contours with same topology.
a=np.array([[0,1.8],[1.8,0],[20.28,0],[22.08,1.8],[22.08,5.4],[20.28,7.2],[1.8,7.2],[0,5.4]],dtype=np.float32)
b=a*np.array([34.62/22.08,14.58/7.2])
h=np.array([[0,0],[23.31,0],[23.31,7.2],[0,7.2]],dtype=np.float32)
refs=[dict(code='PL-D',category='MATERIALS',signature=signature(a)),dict(code='H-9.4',category='HARDWARE',signature=signature(h))]
cats={'PL-D':{'MATERIALS'},'H-9.4':{'HARDWARE'}}
assert classify(b,'PL-D',refs,cats,'polygon_8')[1]=='LEARNED_MATCH'
assert classify(h*np.array([34.2/23.31,2]),'H-9.4',refs,cats,'polygon_4')[1]=='LEARNED_MATCH'
assert classify(h,'PL-D',refs,cats,'polygon_4')[1]=='SHAPE_MISMATCH'
assert classify(h,'H-1.9',refs,cats,'polygon_4')[:2]==('HARDWARE','LEARNED_MATCH')
assert REF.fullmatch('A/S1') and REF.fullmatch('B/D5') and REF.fullmatch('1/1.2')
# One local schedule, two parent elevations, one tag per group.
p=page(1,['H-1','H-2'],[tag('H-1','1:1'),tag('H-2','1:2')],[view('1:1','ELEVATION'),view('1:2','ELEVATION')]);q=validate(data([p]));assert q['summary']=={'PASS':4},q
# Shared plan across distinct module families: preserve both parent contexts.
p1=page(1,['H-1'],[],[view('1:1','ELEVATION')]);p1['sheet_id']='MW3.2'
p2=page(2,['H-2'],[],[view('2:1','ELEVATION')]);p2['sheet_id']='MW5.3'
p3=page(3,['H-1'],[tag('H-1','3:1')],[view('3:1','PLAN')],[ref('3:1','1:1'),ref('3:1','2:1')]);p3['sheet_id']='MW3.1'
q=validate(data([p1,p2,p3]));fs=[f for f in q['findings'] if f.get('view_id')=='3:1'];assert {tuple(f['applicable_pages']):f['status'] for f in fs}=={(1,):'PASS',(2,):'REVIEW_REQUIRED'},fs
# Preliminary code text not part of drawing QC.
p3['page_role']='UNCLASSIFIED';assert not any(f.get('view_id')=='3:1' for f in validate(data([p1,p2,p3]))['findings'])
print('PASS: nonuniform octagon/rectangle, topology mismatch, unknown tag, S/D references, collective usage, shared plan scope, preliminary exclusion')
