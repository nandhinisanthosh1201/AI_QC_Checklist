from bubble_qc import check_bubbles
from bubble_terminal import report_bubbles
from contextlib import redirect_stdout
from io import StringIO

def v(i,t,title): return dict(id=i,view_id=i.split(':')[1],type=t,view_title=title)
def p(n,s,vs,refs=None): return dict(page=n,sheet_id=s,page_role='DRAWING',views=vs,references=refs or [])
def r(sheet,view,src): return dict(reference=view+'/'+sheet,target_sheet=sheet,target_view=view,source_view=src,reference_origin='GRAPHICAL_BUBBLE',bbox=[1,1,20,20])
# good, wrong room, wrong type, missing view, missing sheet
a=p(1,'1.1',[v('1:1','PLAN','PLAN - ALL-GENDER 204')],[r('1.2','1','1:1'),r('1.3','4','1:1'),r('1.4','1','1:1'),r('1.2','9','1:1'),r('9.9','1','1:1')])
b=p(2,'1.2',[v('2:1','ELEVATION','ELEVATION SOUTH - ALL-GENDER 204')])
c=p(3,'1.3',[v('3:4','ELEVATION','ELEVATION SOUTH - ALL-GENDER 203')])
d=p(4,'1.4',[v('4:1','PLAN','KEY PLAN - ALL-GENDER 204')])
q=check_bubbles({'pages':[a,b,c,d]})
assert q['callout_summary']=={'PASS':1,'FAIL':4},q['callout_summary']
assert 'REVIEW_REQUIRED' not in q['callout_summary']
reasons=[x['reason'] for x in q['findings'] if x['kind']=='CALLOUT_BUBBLE']
assert reasons==['EXACT_ELEVATION_GROUP_MATCH','ROOM_NUMBER_MISMATCH','TARGET_VIEW_TYPE_MISMATCH','TARGET_VIEW_NOT_FOUND','TARGET_SHEET_NOT_FOUND'],reasons
s=StringIO()
with redirect_stdout(s): counts=report_bubbles(q,'synthetic')
out=s.getvalue(); assert 'REVIEW REQUIRED: 0' in out and counts['FAIL']==4 and counts['PASS']==1
print('PASS: strict callout PASS/FAIL, room-group mismatch, wrong type, missing drawing, missing sheet')
