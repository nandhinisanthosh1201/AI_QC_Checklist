"""Parent-context and schedule-scope regression tests (synthetic)."""
from phase3_validation import validate
from test_v35 import page,view,tag,ref,data

def fs(result,code,view_id=None):
    return [f for f in result['findings'] if f['code']==code and f.get('view_id')==view_id]

# Pacific-style: two parents, independent schedules, a shared standard section.
a=page(10,['H-1.2','H-2.4'],[],[view('10:1','ELEVATION')],[ref('10:1','32:1')]);a['sheet_id']='1.3'
b=page(14,['H-4.1.2','H-9.0'],[],[view('14:1','ELEVATION')],[ref('14:1','32:1')]);b['sheet_id']='1.7'
c=page(32,[],[tag('H-1.2','32:1')],[view('32:1','SECTION')]);c['sheet_id']='S1'
x=data([a,b,c]);q=validate(x)
assert q['schedule_applicability']=={'10':['10:1'],'14':['14:1']},q['schedule_applicability']
assert {tuple(f['parent_elevation_ids']):f['status'] for f in fs(q,'H-1.2','32:1')}=={('10:1',):'PASS',('14:1',):'REVIEW_REQUIRED'}
assert fs(q,'H-1.2')[0]['status']=='PASS'
assert fs(q,'H-9.0')[0]['kind']=='UNUSED_TAG'
# Independent missing drawing tag must fail even if code exists in unrelated module.
d=page(20,['H-NEW'],[tag('H-NEW','20:1')],[view('20:1','ELEVATION')]);c['candidates'].append(tag('H-NEW','32:1'))
q=validate(data([a,b,c,d]));assert all(f['kind']=='UNSCHEDULED_TAG' for f in fs(q,'H-NEW','32:1'))
# Two independent parent sheets with identical schedules do not pool via a standard section.
a['tables'][0]['rows']=b['tables'][0]['rows']=[dict(label='H-9.0',description='test',label_bbox=[1,1,8,8])]
a['candidates']=[tag('H-9.0','10:1')];c['candidates']=[];q=validate(data([a,b,c]));assert {f['page']:f['status'] for f in fs(q,'H-9.0')}=={10:'PASS',14:'FAIL'}
# Explicit matching repeated schedule on a genuinely shared plan permits pooling.
p=page(8,['H-9.0'],[],[view('8:1','PLAN')],[ref('8:1','10:1'),ref('8:1','14:1')]);q=validate(data([p,a,b,c]));assert all(f['status']=='PASS' for f in fs(q,'H-9.0')),fs(q,'H-9.0');assert q['schedule_applicability']['14']==['10:1','14:1']
# A differing child schedule cannot silently govern the parent.
p['tables'][0]['rows'][0]['label']='H-4.1';q=validate(data([p,a,b,c]));assert fs(q,'H-4.1')[0]['status']=='REVIEW_REQUIRED'
# Missing parent schedule: even audited absence must not become UNSCHEDULED.
a['tables']=[];a['candidates']=[tag('H-NEW','10:1')];q=validate(data([a]));assert fs(q,'H-NEW','10:1')[0]['status']=='REVIEW_REQUIRED'
print('PASS: independent parent contexts, shared sections, unrelated schedules, repeated shared-plan scopes, differing child schedule, missing parent schedule')
