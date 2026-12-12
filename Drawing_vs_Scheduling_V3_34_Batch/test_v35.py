"""V3.5 regression: physical titles, source ownership and local decisions."""
import pymupdf as pdf
from view_geometry import physical_titles,owner
from phase3_validation import validate

def tag(c,v):return dict(tag=c,category='HARDWARE',shape_bbox=[10,10,20,20],view_id=v,shape_match='LEARNED_MATCH')
def row(c):return dict(label=c,label_bbox=[1,1,8,8],description='test')
def ref(src,target):return dict(source_view=src,target_candidates=[target] if target else [],reference='A/S1',bbox=[1,1,2,2])
def page(n,codes,ts,views,refs=(),warnings=()):return dict(page=n,sheet_id=str(n),page_role='DRAWING',views=views,tables=[dict(category='HARDWARE',rows=[row(c) for c in codes])],candidates=ts,references=list(refs),warnings=list(warnings))
def view(n,typ):return dict(id=n,type=typ)
def data(ps):return dict(pages=ps,routing=dict(method='GROUP_BASED',suggested_method='GROUP_BASED',common_candidate_pages=[],local_pages=[p['page'] for p in ps],uncertain=False))
with pdf.open() as doc:
    p=doc.new_page(width=850,height=600)
    for x,number in [(40,'A'),(420,'B')]:
        p.insert_text((x,480),number,fontsize=22)
        p.insert_text((x+35,475),'SECTION - REGISTRATION DESK',fontsize=15)
        p.insert_text((x+35,490),'SCALE 1:8',fontsize=9)
    vv=physical_titles(p,[])
    assert {v['view_id'] for v in vv}=={'A','B'},vv
info={'views':[dict(id='upper',bbox=[135,833,603,867]),dict(id='lower',bbox=[721,1539,1135,1573])]}
assert owner(info,pdf.Rect(926,772,971,817))=='upper'
# Matching multiple roots, alternate schedule and independent orphan protection.
p1=page(1,['H-1'],[],[view('1:1','ELEVATION')],[ref('1:1','3:1')]);p2=page(2,['H-1'],[],[view('2:1','ELEVATION')],[ref('2:1','3:1')]);p3=page(3,['H-1'],[tag('H-1','3:1')],[view('3:1','SECTION')]);x=data([p1,p2,p3]);r=validate(x);assert all(f['status']=='PASS' for f in r['findings']),r
p2['tables'][0]['rows']=[row('H-2')];r=validate(x);assert {tuple(f['parent_elevation_ids']):f['status'] for f in r['findings'] if f['page']==3 and f.get('view_id')}=={('1:1',):'PASS',('2:1',):'REVIEW_REQUIRED'}
p=page(1,['H-1'],[tag('H-NEW','1:1')],[view('1:1','ELEVATION')]);x=data([p]);r=validate(x);assert any(f['kind']=='UNSCHEDULED_TAG' and f['code']=='H-NEW' for f in r['findings'])
p['warnings']=['Header unresolved: PLUMBING'];assert any(f['kind']=='UNSCHEDULED_TAG' for f in validate(x)['findings'])
p['warnings']=['Header unresolved: HARDWARE'];assert not any(f['kind']=='UNSCHEDULED_TAG' for f in validate(x)['findings'])
p['warnings']=[];p['references']=[ref('1:1',None)];assert not any(f['kind']=='UNSCHEDULED_TAG' for f in validate(x)['findings'])
p['references']=[];p['candidates']=[tag('H-1','1:2')];p['views'].append(view('1:2','SECTION'));assert not any(f['kind']=='UNUSED_TAG' for f in validate(x)['findings']);assert any(f.get('possible_usage') for f in validate(x)['findings'])
print('PASS: duplicate physical titles, upper-view ownership, multiple matching/conflicting parents, automated local unscheduled, category-specific warnings, unresolved references, orphan usage protection')
