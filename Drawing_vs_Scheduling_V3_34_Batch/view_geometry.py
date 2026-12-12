"""View titles are physical occurrences, never deduplicated by title text."""
from page_cache import text as cached_text, drawings as cached_drawings, scoped
import re
import pymupdf as pdf
from collections import defaultdict
TITLE=re.compile(r'^(?:(?:[A-Z][0-9]?|\d{1,3}|KP\d?)\s+)?(?:KEY\s+PLAN|(?:OVERALL\s+)?(?:FLOOR\s+)?PLAN|ELEVATION|SECTION|(?:ENLARGED\s+)?DETAIL)\b',re.I)
NUMBER=re.compile(r'^(?:[A-Z][0-9]?|\d{1,3}|KP\d?)$',re.I)

def physical_titles(page, fallback):
    lines=[]
    for b in cached_text(page,'dict')['blocks']:
        for l in b.get('lines',[]):
            t=' '.join(s['text'].strip() for s in l['spans']).strip()
            if t:lines.append((pdf.Rect(l['bbox'])*page.rotation_matrix,t))
    words=[(pdf.Rect(w[:4])*page.rotation_matrix,w[4]) for w in cached_text(page,'words')]
    scales=[(r,t) for r,t in lines if re.match(r'^SCALE\s*\d',t,re.I)]
    out=[]
    for r,t in lines:
        if not TITLE.match(t) and not re.search(r"\b(?:SECTION|ELEVATION|DETAIL|PLAN)\s*$",t,re.I):continue
        # Anchor to an independent SCALE line directly underneath this title.
        opts=[(abs(s.x0-r.x0)+abs(s.y0-r.y1),s,st) for s,st in scales if -4<=s.y0-r.y1<=25 and -12<=s.x0-r.x0<=100]
        if not opts:continue
        _,s,st=min(opts,key=lambda x:x[0]); x=s.x0
        ns=[(abs(w.x1-x),w,txt.upper()) for w,txt in words if NUMBER.fullmatch(txt) and x-100<=w.x0<=x+4 and w.x1<=x+5 and abs(w.y0-r.y0)<=15 and w.height>=12]
        if not ns:continue
        _,nr,number=min(ns,key=lambda z:z[0]); title=re.sub(r'^'+re.escape(number)+r'\s+','',t,flags=re.I)
        ar=[(abs(a.x0-x)+abs(a.y0-s.y1),at) for a,at in lines if re.match(r'^ARCH\s*REF',at,re.I) and abs(a.x0-x)<25 and -5<=a.y0-s.y1<=30]
        bbox=r|nr|s
        if any(z.get('view_id')==number and pdf.Rect(z['bbox']).intersects(bbox) for z in out):continue
        out.append(dict(page=page.number+1,view_id=number,view_title=title,arch_ref=min(ar)[1].split(':',1)[-1].strip() if ar else None,scale=st,bbox=[round(z,1) for z in bbox]))
    # Preserve legacy-only title formats, but never duplicate an overlapping physical title.
    for v in fallback:
        r=pdf.Rect(v['bbox'])
        if any(abs(pdf.Rect(z['bbox']).y0-r.y0)<25 and pdf.Rect(z['bbox']).intersects(r) for z in out):continue
        out.append(dict(v))
    return sorted(out,key=lambda v:(v['bbox'][1],v['bbox'][0]))

def owner(info,r):
    x,y=(r.tl+r.br)*.5; opts=[]
    for v in info['views']:
        a,b,c,d=v['bbox']
        if y>b+8:continue
        # Vertical proximity is important: a callout in an upper elevation must
        # not be assigned to a lower section merely because x aligns with it.
        dx=max(a-x, x-c,0); dy=max(0,b-y)
        score=dx+abs(x-(a+c)/2)*.15+dy*1.1
        opts.append((score,v['id']))
    opts.sort()
    return opts[0][1] if opts and (len(opts)==1 or opts[1][0]-opts[0][0]>=15) else None

def refresh_relationships(data,doc,kind):
    """Replay existing extraction using physical title/ownership geometry only."""
    targets=defaultdict(list)
    for p,info in zip(doc,data['pages']):
        info['views']=physical_titles(p,info['views'])
        for j,v in enumerate(info['views'],1):
            v['id']=f"{info['page']}:{j}";v['type']=kind(v['view_title'])
            if v.get('view_id'):targets[(info['sheet_id'].upper(),str(v['view_id']).upper())].append(v['id'])
        for t in info['candidates']:t['view_id']=owner(info,pdf.Rect(t['shape_bbox']))
        for r in info['references']:r['source_view']=owner(info,pdf.Rect(r['bbox']))
        for cat in ('MATERIALS','HARDWARE'):info[cat]=[t for t in info['candidates'] if t['category']==cat]
    for info in data['pages']:
        for r in info['references']:
            r['target_candidates']=targets[(r['target_sheet'].upper(),r['target_view'].upper())]
            r['status']='RESOLVED_CANDIDATE' if len(r['target_candidates'])==1 and r['source_view'] else 'REVIEW_REQUIRED'
    return data
