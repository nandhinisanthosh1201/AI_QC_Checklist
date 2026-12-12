"""V3.12: positive-evidence relationship and schedule recovery.
No project, module, sheet or tag-code exceptions. Missing evidence never proves absence.
"""
import re
from collections import defaultdict


def caption_owner(page, ref, views, locator):
    """Recover a unique physically adjacent caption, including its full height.
    A bubble at the caption's baseline may be below the title's top coordinate.
    Only use strong proximity, not a nearest-neighbour guess across the sheet.
    """
    q=ref.get('bbox'); targets=ref.get('target_candidates',[])
    if not q or len(targets)!=1 or targets[0] not in views:return None
    w,h=q[2]-q[0],q[3]-q[1]
    if min(w,h)<9 or not .65<=w/h<=1.5:return None
    x,y=(q[0]+q[2])/2,(q[1]+q[3])/2
    target=views[targets[0]]; opts=[]
    for v in page['views']:
        if locator(v) or v['id']==target['id'] or not v.get('bbox'):continue
        if target['type']=='ELEVATION' and v['type'] not in ('PLAN','PLAN_SECTION'):continue
        a,b,c,d=v['bbox']
        # Distance to caption rectangle, not its top edge.
        dx=max(a-x,x-c,0);dy=max(b-y,y-d,0)
        if dy<=h*.45 and dx<=max(2*w,45):opts.append((dy+dx*.35,v['id']))
    opts.sort()
    if len(opts)!=1 and (not opts or opts[1][0]-opts[0][0]<max(w,h)):return None
    return opts[0][1]


def title_type_recovery(title):
    """A single typo in a leading, unambiguous long view-type word.
    Do not fuzz short identifiers or sheet/view numbers.
    """
    token=re.match(r'^\s*([A-Z]{6,12})\b',str(title).upper())
    if not token:return None
    token=token[1]
    def near(a,b):
        if a==b:return True
        if abs(len(a)-len(b))>1:return False
        if len(a)==len(b):
            dif=[i for i,(x,y) in enumerate(zip(a,b)) if x!=y]
            return len(dif)==1 or (len(dif)==2 and dif[1]==dif[0]+1 and a[dif[0]]==b[dif[1]] and a[dif[1]]==b[dif[0]])
        if len(a)<len(b):a,b=b,a
        return any(a[:i]+a[i+1:]==b for i in range(len(a)))
    opts=[v for v in ('ELEVATION','SECTION','DETAIL') if near(token,v)]
    return opts[0] if len(opts)==1 else None


def refine_relationships(data, locator):
    views={v['id']:v for p in data['pages'] for v in p['views']}
    exact=defaultdict(list)
    for p in data['pages']:
        for v in p['views']:
            if p.get('sheet_id') and v.get('view_id'):
                exact[(str(p['sheet_id']).strip().upper(),str(v['view_id']).strip().upper())].append(v['id'])
    changes=[]
    # Recover only the type of an already extracted physical view, never invent
    # its identity. The title text and original type remain in the audit trail.
    for p in data['pages']:
        for v in p['views']:
            recovered=title_type_recovery(v.get('view_title','')) if v.get('type')=='UNKNOWN' and v.get('view_id') and v.get('bbox') else None
            if recovered:
                v['v312_original_type']=v['type'];v['type']=recovered
                changes.append(dict(page=p['page'],view_id=v['id'],title=v.get('view_title'),method='UNAMBIGUOUS_VIEW_TYPE_TYPO',recovered_type=recovered))
    for p in data['pages']:
        for r in p['references']:
            if r.get('validation_excluded') or locator(views.get(r.get('source_view'),{})):continue
            if not r.get('target_candidates'):
                ts=exact[(str(r.get('target_sheet','')).strip().upper(),str(r.get('target_view','')).strip().upper())]
                if len(ts)==1:r.setdefault('v312_original_target_candidates',list(r.get('target_candidates',[])));r['target_candidates']=ts;changes.append(dict(page=p['page'],reference=r['reference'],method='EXACT_TARGET_ID_RECOVERY',target_view=ts[0]))
            src=caption_owner(p,r,views,locator)
            if src and src!=r.get('source_view'):
                old=r.get('source_view')
                # Existing owners are changed only for an elevation reference
                # with a physically adjacent plan/plan-section caption, or a
                # mistaken self-reference. Missing owners can be recovered.
                if old in views and old!=r['target_candidates'][0] and views[r['target_candidates'][0]]['type']!='ELEVATION':continue
                r.setdefault('v312_original_source_view',old); r['source_view']=src;r['status']='RESOLVED_CANDIDATE';r['source_recovery']='UNIQUE_PHYSICAL_CAPTION_BAND'
                changes.append(dict(page=p['page'],reference=r['reference'],old_source_view=old,source_view=src,target_view=r['target_candidates'][0],method=r['source_recovery']))
    data.setdefault('v312_relationship_changes',[]).extend(changes)
    return data


def relevant_compact_warning(page):
    # An isolated short MATERIAL/HARDWARE word is not a verified schedule.
    # Keep ambiguous schedule evidence where a table or a region was detected.
    return not (page.get('schedule_role')=='NONE' and not page.get('tables') and not page.get('legacy_schedule_hints') and not any(r.get('kind')=='schedule' for r in page.get('regions',[])) and page.get('views') and all(v['type'] in ('SECTION','DETAIL') for v in page['views']))


def parent_schedule_consensus(root, pages, views, vp, adj, parents, schedules, signature, local):
    """Positive-only fallback when an elevation genuinely has no local table.
    Require independent, directly linked same-module sheets whose relevant
    views are exclusively owned by this parent. Only exact repeated rows
    are eligible; differing rows and missing evidence cannot support FAIL.
    """
    n=vp[root];p=pages[n]
    if schedules.get(n) or p.get('schedule_role')!='NONE' or p.get('legacy_schedule_hints') or p.get('schedule_heading_evidence') is not False or p.get('warnings'):return {}
    mod=str(p.get('mod_number','')).strip().upper()
    if not mod or not re.search(r'\w',mod) or mod in ('N/A','NA','NONE','UNKNOWN'):return {}
    eligible=set()
    for v in adj[root]:
        sn=vp[v];sp=pages[sn]
        if sn==n or sn not in local or str(sp.get('mod_number','')).strip().upper()!=mod or views[v]['type'] not in ('PLAN','PLAN_SECTION','SECTION'):continue
        if parents[v]!={root}:continue
        if any(w['type']=='ELEVATION' for w in sp['views']):continue
        if any(w['type'] not in ('PLAN','PLAN_SECTION','SECTION','DETAIL') for w in sp['views']):continue
        if not all(parents[w['id']]=={root} for w in sp['views']):continue
        if not schedules.get(sn):continue
        eligible.add(sn)
    if len(eligible)<2:return {}
    # Require exact signature agreement for a row in every eligible schedule
    # and reject duplicate/conflicting definitions within a single page.
    indices=[]
    for sn in sorted(eligible):
        d=defaultdict(set)
        for row in schedules[sn]:d[(row['category'],row['code'])].add(signature(row))
        indices.append(d)
    shared=set(indices[0]).intersection(*(set(d) for d in indices[1:]))
    out={}
    for k in shared:
        if len(indices[0][k])==1 and all(d[k]==indices[0][k] for d in indices):out[k]=set(eligible)
    return out
