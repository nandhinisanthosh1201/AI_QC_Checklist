"""Sheet-level grouping, graphical references and schedule expectation policy."""
from page_cache import text as cached_text, drawings as cached_drawings, scoped
import re
from math import hypot


def schedule_optional(page):
    """Only verified section/detail series without actual material/hardware rows.
    Never ignore an extracted schedule or a specific extraction error.
    """
    return bool(re.fullmatch(r'[SD][ ._-]?\d+(?:[.-]\d+)*',str(page.get('sheet_id','')).strip(),re.I)
        and page.get('page_role')=='DRAWING' and page.get('views')
        and all(v.get('type') in ('SECTION','DETAIL') for v in page['views'])
        and not any(t.get('rows') and t.get('category','').upper() in ('MATERIAL','MATERIALS','HARDWARE','FINISH','FINISHES') for t in page.get('tables',[])))


def prepare_pages(data):
    for p in data['pages']:
        if schedule_optional(p):
            p['v313_schedule_expectation']='PARENT_ELEVATION_ONLY'
            p['v313_ignored_schedule_warnings']=[w for w in p.get('warnings',[]) if w.startswith('Possible compact schedule')]
    data['sheet_groups']={str(p['page']):[v['id'] for v in p['views']] for p in data['pages'] if p.get('page_role')=='DRAWING'}


def graphical_evidence(page, info):
    """Classify saved/native references with vector bubble evidence. Text-only
    and continuation notes are excluded, but original records remain auditable.
    """
    import pymupdf as pdf
    from legacy_drawing import get_display_drawings, get_display_words
    from phase2_drawing_extractor import center
    if not info.get('references'):return
    lines=[]
    for b in cached_text(page,'dict')['blocks']:
        for l in b.get('lines',[]):
            text=' '.join(s['text'] for s in l['spans'])
            if re.search(r'\bCONTINUATION\b',text,re.I):lines.append((pdf.Rect(l['bbox'])*page.rotation_matrix,text))
    words=get_display_words(page); shapes=[]
    for path in get_display_drawings(page):
        r=path.get('rect')
        if not r or not (9<=min(r.width,r.height) and max(r.width,r.height)<=max(65,min(page.rect.width,page.rect.height)*.055) and .65<=r.width/r.height<=1.5):continue
        items=path.get('items',[])
        if not (any(i[0]=='c' for i in items) or path.get('closePath') or len(items)>=3):continue
        shapes.append(r)
    for ref in info['references']:
        q=pdf.Rect(ref['bbox']); c=center(q)
        nearby=[t for r,t in lines if (r+(-18,-18,18,18)).intersects(q)]
        # Continuation references appear in text beside a match line, not a callout.
        if nearby and (q.width/q.height<.65 or q.width/q.height>1.5 or ref.get('reference_origin')=='TEXT'):
            ref['v313_excluded']='CONTINUATION_NOTE';ref['v313_note_evidence']=nearby;continue
        if ref.get('reference_origin')=='GRAPHICAL_BUBBLE' or ref.get('v312_only'):
            ref['v313_graphical_evidence']='NATIVE_BUBBLE';continue
        a=str(ref.get('target_view','')).upper(); b=str(ref.get('target_sheet','')).upper()
        hits=[]
        for r in shapes:
            if not r.contains(c):continue
            text=[w[4].upper() for w in words if r.contains(center(pdf.Rect(w[:4])))]
            if text==[a+'/'+b] or (len(text)==2 and set(text)=={a,b}):hits.append(r)
        if hits:ref['v313_graphical_evidence']='NATIVE_BUBBLE';continue
        ref['v313_excluded']='NON_GRAPHICAL_REFERENCE'


def supplement_graphics(data,doc):
    if len(doc)!=len(data['pages']):raise ValueError('PDF page count does not match extraction')
    for page,info in zip(doc,data['pages']):graphical_evidence(page,info)
    data['v313_reference_evidence_verified']=True
    return data


def recover_sheet_sources(data,locator):
    """Nearest extracted drawing caption, no guessed target. Locator views and
    shared standard section/detail scopes remain separate at secondary level.
    """
    views={v['id']:v for p in data['pages'] for v in p['views']};events=[]
    for p in data['pages']:
        for r in p['references']:
            if r.get('v313_excluded') or r.get('validation_excluded') or r.get('reference_type')=='EXTERNAL_DESCRIPTIVE_NOTE' or r.get('source_view') in views:continue
            targets=r.get('target_candidates',[]);q=r.get('bbox')
            if len(targets)!=1 or targets[0] not in views or not q:continue
            target=views[targets[0]]
            if locator(target):continue
            x,y=(q[0]+q[2])/2,(q[1]+q[3])/2
            opts=[]
            for v in p['views']:
                if locator(v) or v['id']==target['id'] or not v.get('bbox'):continue
                if target['type']=='ELEVATION' and v['type'] not in ('PLAN','PLAN_SECTION'):continue
                if v['type'] not in ('PLAN','PLAN_SECTION','SECTION','DETAIL','ELEVATION'):continue
                a,b,c,d=v['bbox'];dist=hypot(max(a-x,x-c,0),max(b-y,y-d,0));opts.append((dist,v['id'],max(b-y,y-d,0)))
            if not opts:continue
            opts.sort(); near_band=[o for o in opts if o[2]<=max(12,(q[3]-q[1])*.65)]
            if near_band:opts=sorted(near_band)
            src=opts[0][1]
            r['v313_original_source_view']=r.get('source_view');r['source_view']=src;r['status']='RESOLVED_CANDIDATE';r['source_recovery']='NEAREST_SHEET_VIEW_CAPTION'
            events.append(dict(page=p['page'],reference=r['reference'],source_view=src,target_view=targets[0],distance=round(opts[0][0],2)))
    data.setdefault('v313_source_recovery',[]).extend(events)


def expand_single_parent_sheet_groups(pages,views,vp,parents,descendants,adj,locator):
    """All sheet views share a primary group. Secondary fallback only for
    unowned same-sheet views with one unambiguous parent schedule sheet; shared S/D libraries
    and sheets with competing roots never pool unrelated schedule scopes.
    """
    changes=[]
    for n,p in pages.items():
        members=[v for v in p['views'] if not locator(v) and v.get('type') in ('PLAN','PLAN_SECTION','SECTION','DETAIL','ELEVATION')]
        roots=set().union(*(parents.get(v['id'],set()) for v in members)) if members else set()
        if not roots or len({vp[r] for r in roots})!=1 or schedule_optional(p):continue
        # Multiple elevations on one sheet share that sheet's physical schedule.
        # Different parent sheets are not merged, even if their codes match.
        # Require actual sheet identity and native view caption evidence.
        if not p.get('sheet_id') or not all(v.get('bbox') for v in members):continue
        for v in members:
            k=v['id']
            if parents.get(k) or v['type']=='ELEVATION':continue
            # Only sheet-level fallback for plan views; do not merge unrelated
            # independent standard sections/details by sheet proximity alone.
            if v['type'] not in ('PLAN','PLAN_SECTION'):continue
            stack=[k]; seen=set()
            while stack:
                child=stack.pop()
                if child in seen:continue
                seen.add(child)
                if parents.get(child) and not parents[child]<=roots:continue
                parents[child].update(roots)
                for root in roots:descendants[root].add(child)
                stack.extend(adj[child]-seen)
            changes.append(dict(page=n,view_id=k,parents=sorted(roots),method='SINGLE_APPLICABLE_PARENT_SHEET'))
    return changes
