from phase3_validation import validate

def row(code):return dict(label=code,label_bbox=[1,1,8,8],description='test')
def tag(code,v):return dict(tag=code,category='HARDWARE',shape_bbox=[10,10,20,20],view_id=v)
def page(n,codes,ts,typ='ELEVATION',refs=None):return dict(page=n,sheet_id=str(n),page_role='DRAWING',views=[dict(id=f'{n}:1',type=typ)],tables=[dict(category='HARDWARE',rows=[row(c) for c in codes])] if codes else [],candidates=[tag(c,f'{n}:1') for c in ts],references=refs or [],warnings=[])
def audit(n):return dict(routing_confirmed=True,drawing_set_complete=True,verified_extraction_pages=list(range(1,n+1)),verified_scope_pages=list(range(1,n+1)),verified_relationship_pages=list(range(1,n+1)))
def data(ps,method,common,local):return dict(pages=ps,primary_groups=[[p['page'] for p in ps if p['page_role']=='DRAWING']],routing=dict(method=method,suggested_method=method,common_candidate_pages=common,local_pages=local,uncertain=False))
p=page(1,['H-1','H-2'],[]);p['page_role']='SCHEDULE_OR_PRELIMINARY';x=data([p,page(2,[],['H-1','H-3'])],'COMMON_SCHEDULE',[1],[])
r=validate(x,audit(2));assert r['summary']=={'PASS':2,'FAIL':2},r
assert {f['kind'] for f in r['findings'] if f['status']=='FAIL'}=={'UNUSED_TAG','UNSCHEDULED_TAG'}
assert not any(f['status']=='FAIL' for f in validate(x)['findings'])
ref=dict(source_view='1:1',target_candidates=['2:1'],reference='1/2',bbox=[1,1,2,2]);x=data([page(1,['H-1','H-2'],[],refs=[ref]),page(2,[],['H-1','H-3','H-4'],'SECTION'),page(3,['H-3'],[])],'GROUP_BASED',[],[1,3]);r=validate(x,audit(3));d={f['code']:f['status'] for f in r['findings'] if f['page']==2};assert d=={'H-1':'PASS','H-3':'FAIL','H-4':'FAIL'},d
assert any(f['code']=='H-2' and f['kind']=='UNUSED_TAG' for f in r['findings'])
print('PASS: common matches, unused, unscheduled, no unaudited FAIL, parent match, unrelated schedule excluded, group unused')

# Secondary-only regression tests: cross-primary-group links, nested links, cycles,
# related alternate schedule, unrelated view on a related sheet, unresolved references.
def ref(src,target):return dict(source_view=src,target_candidates=[target] if target else [],reference='test',bbox=[1,1,2,2])
p1=page(1,['H-1','H-2'],[],refs=[ref('1:1','3:1')]);p2=page(2,['H-4'],['H-2']);p3=page(3,['H-3'],['H-3'],'SECTION',[ref('3:1','4:1')]);p4=page(4,[],['H-1','H-4'],'DETAIL',[ref('4:1','3:1')]);p4['views'].append(dict(id='4:2',type='DETAIL'));p4['candidates'].append(tag('H-2','4:2'))
x=data([p1,p2,p3,p4],'GROUP_BASED',[],[1,2,3]);x['primary_groups']=[[1,2],[3,4]]
r=validate(x,audit(4));assert r['secondary_groups']['1:1']==['1:1','3:1','4:1']
def find(page,code,kind=None):return next(f for f in r['findings'] if f['page']==page and f['code']==code and (kind is None or f['kind']==kind))
assert find(4,'H-1')['status']=='PASS'
assert find(3,'H-3','DRAWING_REVIEW')['other_matching_pages']==[3]
assert find(4,'H-4')['status']=='FAIL'
assert find(1,'H-2')['kind']=='UNUSED_TAG'
assert find(4,'H-2')['status']=='REVIEW_REQUIRED'
assert find(4,'H-1')['related_pages']==[1,3,4]
x['primary_groups']=[[1],[2],[3],[4]];assert validate(x,audit(4))['findings']==r['findings']
p3['references'].append(ref('3:1',None));r=validate(x,audit(4));assert find(4,'H-4')['status']=='REVIEW_REQUIRED';assert find(1,'H-2')['status']=='REVIEW_REQUIRED'
assert not any(f['status']=='FAIL' and (f['kind']=='UNSCHEDULED_TAG' or (f['page']==1 and f['code']=='H-2')) for f in validate(x)['findings'])
print('PASS: secondary-only cross-group, recursive/cyclic references, alternate linked schedule, unrelated same-sheet view, primary grouping invariance, unresolved reference protection')

# V3.2 local unused decisions without audit.
x=data([page(1,['H-1.2'],[],refs=[ref('1:1','2:1')]),page(2,[],[],'SECTION')],'GROUP_BASED',[],[1])
def result(x):return next(f for f in validate(x)['findings'] if f['page']==1 and f['code']=='H-1.2' and f['kind'] in ('UNUSED_TAG','SCHEDULE_REVIEW','MATCH'))
assert result(x)['kind']=='UNUSED_TAG',result(x)
x['pages'][0]['tables'][0]['source']='LEGACY_COMPACT'
x['pages'][0]['warnings']=['Possible compact schedule; inspect or use legacy adapter']
assert result(x)['kind']=='UNUSED_TAG',result(x)
x['pages'][1]['warnings']=['Table boundary unresolved: HARDWARE']
assert result(x)['status']=='REVIEW_REQUIRED'
x['pages'][1]['warnings']=[]
x['pages'][1]['references']=[ref('2:1',None)]
assert result(x)['status']=='REVIEW_REQUIRED'
x['pages'][1]['references']=[]
x['pages'][1]['candidates']=[tag('H-1.2','2:1')]
assert result(x)['status']=='PASS' and result(x)['used']
x['pages'][1]['candidates']=[]
x['pages'][0]['views']=[]
assert result(x)['status']=='REVIEW_REQUIRED'
print('PASS: unaudited local unused, compact fallback, extraction warning, unresolved reference, possible usage, missing elevation')
