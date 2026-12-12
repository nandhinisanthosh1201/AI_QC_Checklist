from test_v35 import page,view,ref,data,tag
from phase3_validation import validate
p=page(1,['H-1'],[],[view('1:1','ELEVATION')],[ref('1:1','2:1')]);q=page(2,[],[],[view('2:1','SECTION')]);q['legacy_schedule_hints']=[[1,1,10,10]]
r=validate(data([p,q]));assert len(r['findings'])==1 and r['findings'][0]['status']=='REVIEW_REQUIRED';assert '2' not in r['schedule_applicability'];assert any('hint unresolved' in s for s in r['findings'][0]['uncertainty_reasons'])
p=page(1,[],[tag('H-1','1:1')],[view('1:1','ELEVATION')]);r=validate(data([p]));assert r['findings'][0]['status']=='REVIEW_REQUIRED';assert not r['schedule_applicability']
print('PASS: missing child schedule with hint, missing parent schedule, no phantom schedule entries')
