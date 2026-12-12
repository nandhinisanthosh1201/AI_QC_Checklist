"""Conservative source ownership recovery; no missing target is guessed."""
import re

def locator(v):
    t=v.get('view_title','')
    return bool(re.match(r'^KEY\s+PLAN\b',t,re.I) or (re.search(r'\bFLOOR\s+PLAN\b',t,re.I) and not re.search(r'\bPLAN\s+SECTION\b',t,re.I)))

def recover(data):
    views={v['id']:v for p in data['pages'] for v in p['views']}
    recovered=list(data.get('relationship_recovery',{}).get('recovered',[])); ignored=[]
    for p in data['pages']:
        for r in p['references']:
            src=views.get(r.get('source_view')); targets=r.get('target_candidates',[])
            if (src and locator(src)) or (p['views'] and all(locator(v) for v in p['views'])) or re.fullmatch(r'FP\.?\d+',str(p.get('sheet_id','')),re.I):
                r['validation_excluded']='LOCATOR_REFERENCE';ignored.append({'page':p['page'],'reference':r['reference']});continue
            if src or len(targets)!=1 or targets[0] not in views:continue
            target=views[targets[0]]; q=r.get('bbox')
            if not q:continue
            cx=(q[0]+q[2])/2;cy=(q[1]+q[3])/2; tol=max(12,q[3]-q[1]); eligible=[]
            # If locators are on the sheet, a source below their caption is
            # plausible. Otherwise do not infer that their callout is detailed.
            if any(v.get('bbox') and cy<=v['bbox'][3]+tol for v in p['views'] if locator(v)):continue
            for v in p['views']:
                if locator(v) or v['id']==targets[0] or not v.get('bbox'):continue
                if target['type']=='ELEVATION' and v['type'] not in ('PLAN','PLAN_SECTION'):continue
                if target['type'] not in ('ELEVATION','SECTION','DETAIL','PLAN_SECTION','PLAN'):continue
                a,b,c,d=v['bbox']
                if cy>d+tol:continue
                eligible.append((max(a-cx,cx-c,0)+abs(cx-(a+c)/2)*.15+max(0,b-cy),v))
            eligible.sort(key=lambda t:(t[0],t[1]['id']))
            if not eligible:continue
            v=eligible[0][1]; b=v['bbox']; method=None
            nonloc=[z for z in p['views'] if not locator(z)]
            if target['type']=='ELEVATION' and len(eligible)==1 and len(nonloc)==1:
                method='SINGLE_PLAN_WITH_EXACT_ELEVATION_TARGET'
            elif len(eligible)>=2 and target['type']!='ELEVATION' and abs(cy-b[1])<=tol*1.5 and eligible[1][0]-eligible[0][0]>tol*3 and eligible[0][0]<tol*6:
                # High separation between competing caption bands. A callout
                # in the middle of two section views remains unresolved.
                method='CAPTION_BAND_WITH_UNIQUE_TARGET'
            if not method:continue
            r['source_view']=v['id'];r['status']='RESOLVED_CANDIDATE';r['source_recovery']=method
            recovered.append({'page':p['page'],'reference':r['reference'],'source_view':v['id'],'target_view':targets[0],'method':method})
    data['relationship_recovery']={'recovered':recovered,'excluded_locators':ignored}
    return data
