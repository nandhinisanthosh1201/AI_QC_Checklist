from copy import deepcopy
import pymupdf as pdf
from generalization_v313 import schedule_optional, graphical_evidence, recover_sheet_sources
from phase3_validation import validate
from relationship_recovery import locator
from test_v35 import page,view,tag,ref,data

# A real graphical reference vs an unboxed continuation and an ordinary text reference.
with pdf.open() as doc:
    p=doc.new_page(width=600,height=500)
    p.draw_circle((100,100),18);p.insert_text((97,96),'1',fontsize=9);p.insert_text((91,108),'2.3',fontsize=9)
    p.insert_text((190,200),'REFER TO 7/7.4 FOR CONTINUATION',fontsize=9)
    p.insert_text((190,250),'REFER TO A/2.4 FOR DETAIL',fontsize=9)
    def wordbox(t):return list(p.search_for(t)[0])
    info={'references':[dict(reference='1/2.3',target_view='1',target_sheet='2.3',bbox=[82,82,118,118]),dict(reference='7/7.4',target_view='7',target_sheet='7.4',bbox=wordbox('7/7.4'),reference_origin='TEXT'),dict(reference='A/2.4',target_view='A',target_sheet='2.4',bbox=wordbox('A/2.4'),reference_origin='TEXT')]}
    graphical_evidence(p,info)
    assert info['references'][0]['v313_graphical_evidence']=='NATIVE_BUBBLE',info
    assert info['references'][1]['v313_excluded']=='CONTINUATION_NOTE',info
    assert info['references'][2]['v313_excluded']=='NON_GRAPHICAL_REFERENCE',info

# Section/detail series has no requirement to provide a separate local schedule.
a=page(1,['H-1'],[],[view('1:1','ELEVATION')],[ref('1:1','2:1')]);b=page(2,[],[tag('H-1','2:1')],[view('2:1','SECTION')],warnings=['Possible compact schedule; inspect or use legacy adapter']);b['sheet_id']='S25';b['tables']=[]
assert schedule_optional(b)
q=validate(data([a,b]));assert q['physical_summary']=={'PASS':2},q['physical_summary'];assert len(q['v313_schedule_optional_pages'])==1
b['tables']=[dict(category='HARDWARE',rows=[dict(label='H-1')])];assert not schedule_optional(b)
b['tables']=[];b['sheet_id']='D14';assert schedule_optional(b);b['sheet_id']='MW2.4';assert not schedule_optional(b)

# Exact target, missing source: nearest physical caption recovery; real missing target unchanged.
v1=dict(id='1:1',type='PLAN',view_title='PLAN',bbox=[10,100,100,125]);v2=dict(id='1:2',type='PLAN',view_title='PLAN',bbox=[10,300,100,325]);v3=dict(id='2:1',type='ELEVATION',view_title='ELEVATION',bbox=[10,300,100,325]);r=ref(None,'2:1');r['bbox']=[200,300,230,330];bad=ref(None,None);bad['bbox']=[200,100,230,130]
a=page(1,[],[tag('H-1','1:1'),tag('H-1','1:2')],[v1,v2],[r]);a['tables']=[];b=page(2,['H-1'],[],[v3]);x=data([a,b]);recover_sheet_sources(x,locator);assert r['source_view']=='1:2';assert bad['source_view'] is None
q=validate(x);assert all(f['status']=='PASS' for f in q['findings']),q['summary'];assert q['sheet_groups']['1']==['1:1','1:2']
a['references'].append(bad);q=validate(x);assert len(q['unresolved_references'])==1
print('PASS: optional section/detail schedules, genuine graphical callouts, continuation exclusion, same-sheet fallback, missing-target preservation')
