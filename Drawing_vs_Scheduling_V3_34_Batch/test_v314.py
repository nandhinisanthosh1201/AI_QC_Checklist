from bubble_qc import check_bubbles

def v(i,t,title=''):return dict(id=i,view_id=i.split(':')[1],type=t,view_title=title)
def p(n,s,vs,refs=[]):return dict(page=n,sheet_id=s,page_role='DRAWING',views=vs,references=refs)
def r(s,t,src,**kw):return dict(reference=t+'/'+s,target_sheet=s,target_view=t,source_view=src,reference_origin='GRAPHICAL_BUBBLE',bbox=[1,1,20,20],**kw)
a=p(1,'1.1',[v('1:1','PLAN','PLAN - ROOM 101')],[r('1.2','1','1:1'),r('1.2','9','1:1'),r('9.9','1','1:1'),r('1.2','1',None),r('1.2','1','1:1',v313_excluded='CONTINUATION_NOTE')])
b=p(2,'1.2',[v('2:1','ELEVATION','ELEVATION NORTH - ROOM 101')],[r('1.3','A','2:1')])
c=p(3,'1.3',[v('3:A','SECTION','SECTION - ROOM 101')]);d={'pages':[a,b,c]}
q=check_bubbles(d)
assert q['callout_summary']=={'PASS':1,'FAIL':3},q
assert q['by_check']['SECTION_BUBBLE']=={'REVIEW_REQUIRED':1}
assert len(q['excluded_references'])==1
print('PASS: strict callout target validation, same-sheet source fallback, continuation exclusion; section direction remains separate')
