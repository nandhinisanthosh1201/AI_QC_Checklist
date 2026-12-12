from relationship_recovery import recover
from phase3_validation import validate
from test_v35 import page,view,tag,ref,data
p=page(11,['H-1','H-2'],[tag('H-1','11:1')],[dict(id='11:1',type='PLAN',view_title='PLAN-CAFE',bbox=[100,680,200,710])],[dict(reference='1/1.7',source_view=None,target_candidates=['14:1'],bbox=[650,680,680,710])]);q=page(14,['H-1','H-3'],[tag('H-3','14:1')],[view('14:1','ELEVATION')]);x=data([p,q]);v=validate(x)
assert '11:1' in v['secondary_groups']['14:1'];assert len(v['relationship_recovery']['recovered'])==1
assert {f['code']:f['status'] for f in v['findings'] if f['page']==11 and not f.get('view_id')}=={'H-1':'PASS','H-2':'REVIEW_REQUIRED'}
assert len(validate(x)['relationship_recovery']['recovered'])==1
p['views'].append(dict(id='11:2',type='PLAN',view_title='PLAN 2',bbox=[400,680,500,710]));p['references'][0]['source_view']=None;assert not recover(x)['pages'][0]['references'][0]['source_view']
f=page(6,[],[],[dict(id='6:1',type='PLAN',view_title='FLOOR PLAN - FLOOR 09')],[ref('6:1',None)]);assert not validate(data([f]))['unresolved_references']
print('PASS: single-plan recovery, row-specific schedule validation, replay idempotence, ambiguous ownership, locator exclusion')
