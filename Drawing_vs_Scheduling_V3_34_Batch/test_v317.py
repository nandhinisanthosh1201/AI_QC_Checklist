from test_v316 import v,p,r
from bubble_qc import check_bubbles
floor=p(1,'FP.1',[v('1:1','PLAN','OVERALL FLOOR PLAN - LEVEL 1')],[r('2.1','KP','1:1'),r('9.9','KP','1:1'),r('2.1','1','1:1')])
key=p(2,'2.1',[v('2:KP','PLAN','KEY PLAN'),v('2:1','PLAN','PLAN - ROOM 204')],[r('2.1','1','2:KP'),r('2.1','KP','2:1')])
q=check_bubbles({'pages':[floor,key]})
assert q['callout_summary']=={'PASS':2,'FAIL':3},q
assert [f['reason'] for f in q['findings']]==['EXACT_LOCATOR_TARGET_MATCH','TARGET_SHEET_NOT_FOUND','TARGET_VIEW_TYPE_MISMATCH','EXACT_LOCATOR_TARGET_MATCH','TARGET_VIEW_TYPE_MISMATCH']
print('PASS: context-aware locator routes and strict wrong-target checks')
