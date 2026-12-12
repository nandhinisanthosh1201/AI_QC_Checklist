"""Conservative evidence refinements shared by extraction and replay."""
from page_cache import text as cached_text, drawings as cached_drawings, scoped
import re
from collections import defaultdict, Counter
from pathlib import Path

def output_root(out, source):
    stem=Path(source).stem.strip().rstrip('. ')
    if not stem: raise ValueError('Empty output folder name')
    return Path(out)/stem

def activity_only(description, scope):
    # Require affirmative supply evidence and a bounded finishing-only clause.
    return str(scope).upper()!='BY_OTHERS' and bool(re.search(r'\b(?:DELIVERED|SUPPLIED|FURNISHED)\s+(?:FACTORY[- ]?)?PRIME(?:D)?\b',description,re.I)) and bool(re.search(r'\((?:\s*(?:PREPPING|PREPARATION|PAINTING|SANDING|FILLING(?: OF (?:ATTACHMENT|FASTENER) HOLES)?)(?:\s*[,.;]\s*|\s+AND\s+|\s+))*BY OTHERS\s*\)\s*$',description,re.I)) and description.upper().count('BY OTHERS')==1

def scope_uncertain(row):
    return str(row['scope']).upper()=='BY_OTHERS' or bool(row.get('applicability')) or (not activity_only(row['description'],row['scope']) and 'BY OTHERS' in (row['description']+' '+str(row['scope'])).upper()) or (str(row['scope']).upper()=='PARTIAL_OR_UNCERTAIN' and not activity_only(row['description'],row['scope']))

def filter_candidates(data):
    from relationship_recovery import locator
    known=set(data.get('known_schedule_labels',[]))
    for p in data['pages']:
        views={v['id']:v for v in p['views']}; kept=[]; excluded=p.setdefault('excluded_context_candidates',[])
        for t in p['candidates']:
            # Only reject positively identified building identifiers in locator views.
            if t['tag'] not in known and t.get('status')=='UNKNOWN_TAG_CANDIDATE' and (locator(views.get(t.get('view_id'),{})) or re.fullmatch(r'FP\.?\d+',str(p.get('sheet_id','')),re.I)) and re.fullmatch(r'(?:ELEV(?:ATOR)?|ROOM|RM)[. _-]*\d+[A-Z]?',t['tag'],re.I):
                excluded.append(dict(t,exclusion_reason='BUILDING_IDENTIFIER_IN_LOCATOR_VIEW'))
            else: kept.append(t)
        p['candidates']=kept
        for cat in ('MATERIALS','HARDWARE'):p[cat]=[t for t in kept if t['category']==cat]
    if 'summary' in data:
        data['summary']['candidates']=dict(Counter(t['status'] for p in data['pages'] for t in p['candidates']))
        data['summary']['excluded_context_candidates']=sum(len(p['excluded_context_candidates']) for p in data['pages'])
    return data

def physical_findings(findings):
    groups=defaultdict(list)
    for i,f in enumerate(findings):
        b=f.get('bbox'); key=(f['page'],f['category'],f['code'],'view_id' in f,tuple(round(x,2) for x in b)) if b else ('unlocated',i)
        groups[key].append(f)
    out=[]
    for fs in groups.values():
        # Never suppress a confirmed discrepancy because another context passes.
        rank={'PASS':0,'REVIEW_REQUIRED':1,'FAIL':2}
        f=dict(max(fs,key=lambda x:rank[x['status']]))
        f['evaluation_count']=len(fs)
        f['context_statuses']=dict(Counter(x['status'] for x in fs))
        f['parent_elevation_ids']=sorted({r for x in fs for r in x.get('parent_elevation_ids',[])})
        out.append(f)
    return out

def normalize_orientation(page):
    """Use scale-caption text direction as evidence; never rotate based on page size."""
    import pymupdf as pdf
    from math import atan2, degrees
    votes=Counter()
    for b in cached_text(page,'dict')['blocks']:
        for l in b.get('lines',[]):
            text=' '.join(s['text'] for s in l['spans'])
            if re.match(r'^\s*SCALE\s*[: ]?\s*(?:\d|NTS)',text,re.I):
                x,y=l['dir']; angle=round(degrees(atan2(y,x))/90)*90
                votes[(-angle)%360]+=1
    if not votes:return page.rotation,None
    rot,count=votes.most_common(1)[0]
    old=page.rotation
    if rot==old or count!=sum(votes.values()):return old,None
    original=page.rotation_matrix
    page.set_rotation(rot)
    return old,page.derotation_matrix*original

def restore_coordinates(info, matrix):
    import pymupdf as pdf
    visited=set()
    def walk(obj):
        if id(obj) in visited:return
        if isinstance(obj,dict):
            visited.add(id(obj))
            for k,v in list(obj.items()):
                if (k=='bbox' or k.endswith('_bbox') or k=='header') and isinstance(v,list) and len(v)==4 and all(isinstance(x,(int,float)) for x in v):obj[k]=list(pdf.Rect(v)*matrix)
                elif k=='polygon' and isinstance(v,list):obj[k]=[list(pdf.Point(x)*matrix) for x in v]
                elif k=='legacy_schedule_hints':obj[k]=[list(pdf.Rect(x)*matrix) for x in v]
                else:walk(v)
        elif isinstance(obj,list):
            visited.add(id(obj))
            for v in obj:walk(v)
    walk(info)
