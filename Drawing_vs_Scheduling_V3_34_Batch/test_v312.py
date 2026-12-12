from copy import deepcopy
from test_v35 import page,view,tag,ref,data
from phase3_validation import validate
from generalization_v312 import title_type_recovery
from supplemental_v312 import split_sheets
assert title_type_recovery('ELEVTION EAST - ROOM')=='ELEVATION'
assert title_type_recovery('ELEVATOR ROOM') is None
assert split_sheets('7.3/7.4')==['7.3','7.4'] and not split_sheets('1/7.3')
p=page(1,['H-1'],[tag('H-1','1:1')],[dict(id='1:1',type='UNKNOWN',view_id='1',view_title='ELEVTION EAST',bbox=[100,500,250,525])]);q=validate(data([p]));assert q['physical_summary']=={'PASS':2},q['physical_summary']
a=page(1,[],[tag('H-1','1:1'),tag('H-9','1:1')],[view('1:1','ELEVATION')],[ref('1:1','2:1'),ref('1:1','3:1')]);b=page(2,['H-1'],[],[view('2:1','SECTION')]);c=page(3,['H-1'],[],[view('3:1','SECTION')]);a['tables']=[]
for p in (a,b,c):p.update(mod_number='M',schedule_role='LOCAL' if p['tables'] else 'NONE',schedule_heading_evidence=bool(p['tables']))
x=data([a,b,c]);r=validate(deepcopy(x));assert r['physical_summary']=={'PASS':3,'REVIEW_REQUIRED':1},r['physical_summary']
c['tables'][0]['rows'][0]['description']='Different hardware';r=validate(deepcopy(x));assert not r['related_schedule_consensus'];assert not any(f['status']=='PASS' for f in r['findings'])
p=page(1,['H-1'],[tag('H-X.XX','1:1')],[view('1:1','ELEVATION')]);x=data([p]);assert any(f['kind']=='UNSCHEDULED_TAG' for f in validate(deepcopy(x))['findings']);x['explicit_placeholder_evidence']={'H-X.XX':[{'page':2,'text':'Please provide H-X.XX finish'}]};assert any(f['code']=='H-X.XX' and f['status']=='REVIEW_REQUIRED' for f in validate(x)['findings'])
print('PASS: typo recovery, exact multi-sheet parsing, positive-only fallback, conflicting rows, documented placeholders')
