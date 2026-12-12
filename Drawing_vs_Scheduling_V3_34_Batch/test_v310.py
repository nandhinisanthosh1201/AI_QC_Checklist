"""V3.10 regression assertions; independent of project-specific codes."""
from generalization import output_root, activity_only, physical_findings, normalize_orientation, restore_coordinates, filter_candidates
from pathlib import Path
import pymupdf as pdf
assert output_root('Output','example .pdf') == Path('Output/example')
assert activity_only('MDF, DELIVERED PRIMED (PREPPING, PAINTING, FILLING OF ATTACHMENT HOLES BY OTHERS)','PARTIAL_OR_UNCERTAIN')
assert not activity_only('MDF BY OTHERS','BY_OTHERS')
assert not activity_only('MDF, DELIVERED PRIMED (PAINTING BY OTHERS)','BY_OTHERS')
f=dict(page=1,category='HARDWARE',code='ABC-1',bbox=[1,2,3,4],view_id='1:1',status='PASS',parent_elevation_ids=['1:1'])
assert physical_findings([f,dict(f,status='FAIL',parent_elevation_ids=['2:1'])])[0]['status']=='FAIL'
assert physical_findings([f,dict(f,status='REVIEW_REQUIRED')])[0]['evaluation_count']==2
with pdf.open() as doc:
    p=doc.new_page(width=600,height=400)
    p.insert_text((400,200),'SCALE 1:8',rotate=90)
    p.set_rotation(270)
    old,mat=normalize_orientation(p)
    assert old==270 and p.rotation==90
    q=pdf.Rect(10,20,40,50); info={'bbox':list(q)};restore_coordinates(info,mat)
    assert pdf.Rect(info['bbox'])==q*mat
x={'known_schedule_labels':['H-1'],'pages':[{'sheet_id':'FP.7','views':[],'candidates':[{'tag':'ELEV.123','status':'UNKNOWN_TAG_CANDIDATE','category':'HARDWARE'},{'tag':'H-2','status':'UNKNOWN_TAG_CANDIDATE','category':'HARDWARE'}]}]}
filter_candidates(x);assert [t['tag'] for t in x['pages'][0]['candidates']]==['H-2'];filter_candidates(x);assert len(x['pages'][0]['excluded_context_candidates'])==1
print('PASS: safe output path, activity scope, conflict consolidation, orientation transform, contextual exclusion and idempotence')
