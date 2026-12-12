"""V3.9 native-PDF evidence recovery. No client/page/code-specific rules.

The compact grid path is independent of adjacent equipment/plumbing tables.
Rows are accepted only when a category header, ruled band, aligned code and
nonempty description agree. Existing extractors remain available as fallback.
"""
from page_cache import derived, measured
from page_cache import text as cached_text, drawings as cached_drawings, scoped
import re
import statistics
from collections import defaultdict
import pymupdf as pdf

CODE = re.compile(r'^[A-Z]{1,8}[-_.][A-Z0-9]+(?:[.][A-Z0-9]+)*$', re.I)
SHEET = re.compile(r'^(?:[A-Z]{0,8}\d+(?:[.-]\d+)+|[A-Z]{1,8}\d+|[A-Z]{1,8}\.\d+)$', re.I)
CAT = {'MATL':'MATERIALS','MATERIAL':'MATERIALS','MATERIALS':'MATERIALS',
       'FINISH':'FINISH','FINISHES':'FINISH','HDWE':'HARDWARE','HARDWARE':'HARDWARE'}
OUTSIDE = re.compile(r'^(?:EQUIPMENT|PLUMBING|APPLIANCES?|ACCESSORIES)(?:\s+SCHEDULE)?(?:\s*\([^)]*\))?$', re.I)
QC_C = ((.95,.75,0),(1,0,0),(1,.45,0))

def norm(s): return re.sub(r'\s*([-_.])\s*',r'\1',' '.join(s.upper().split()))
def qc_color(c): return bool(c and len(c)==3 and any(max(abs(a-b) for a,b in zip(c,z))<.015 for z in QC_C))
def bbox(r): return [round(v,3) for v in r]
def mid(r): return (r.tl+r.br)*.5

@derived
def native_lines(page, display=True):
    """Deduplicate native text by location, not content across the sheet."""
    m=page.rotation_matrix if display else pdf.Matrix(1,1)
    seen=set(); out=[]
    for b in cached_text(page,'dict',flags=pdf.TEXTFLAGS_TEXT)['blocks']:
        for l in b.get('lines',[]):
            spans=l.get('spans',[])
            if not spans:continue
            # Exclude only exact generated QC labels, not arbitrary colored text.
            text=' '.join(''.join(s['text'] for s in spans).split())
            if re.fullmatch(r'(?:REVIEW REQUIRED|UNUSED TAG|UNSCHEDULED TAG)(?:\s*\|.*)?',text,re.I) and all(qc_color(((s.get('color',0)>>16&255)/255,(s.get('color',0)>>8&255)/255,(s.get('color',0)&255)/255)) for s in spans):continue
            r=pdf.Rect(l['bbox'])*m; k=(norm(text),tuple(round(v,1) for v in r))
            if k in seen:continue
            seen.add(k);out.append((r,text,max(s.get('size',0) for s in spans)))
    return out

@measured
def sheet_identity(page, previous):
    """Recover a distinct sheet-number field in the title-block footer.
    The unrotated and displayed frames are both considered. A nearby JOB/MOD
    field, corner position and typographic prominence are required. No room
    names, sequential sheet assumptions or nearest-callout guessing.
    """
    candidates=[]
    for display in (False,True) if page.rotation else (False,):
        lines=native_lines(page,display); bounds=page.rect if display else page.rect*page.derotation_matrix
        w,h=bounds.width,bounds.height
        anchors=[(r,t,s) for r,t,s in lines if r.x0>=w*.83 and r.y0>=h*.65 and re.fullmatch(r'(?:JOB|MOD(?:ULE)?|SHEET)\s*(?:#|NO\.?|NUMBER)?\s*:',t,re.I)]
        if not anchors:continue
        for r,t,s in lines:
            v=norm(t)
            if not SHEET.fullmatch(v) or r.x0<w*.86 or mid(r).y<h*.94:continue
            related=[a for a in anchors if 0<r.y0-a[0].y0<h*.25 and abs(mid(r).x-mid(a[0]).x)<w*.11]
            if not related:continue
            typical=statistics.median(a[2] for a in related)
            if s<typical*1.25:continue
            candidates.append((v,s/typical,mid(r).y/h,bbox(r),'display' if display else 'native'))
    distinct={c[0] for c in candidates}
    if len(distinct)!=1:return previous,{'status':'AMBIGUOUS' if distinct else 'FALLBACK','candidates':sorted(distinct)}
    v,ratio,_,r,frame=max(candidates,key=lambda c:(c[1],c[2]))
    return v,{'status':'TITLE_BLOCK_CONFIRMED','previous':previous,'bbox':r,'frame':frame,'font_ratio':round(ratio,2)}

@measured
def module_identity(page,previous):
    lines=native_lines(page,False); bounds=page.rect*page.derotation_matrix
    opts=[]
    for r,t,s in lines:
        if r.x0<bounds.width*.8 or not re.fullmatch(r'MOD(?:ULE)?\s*#\s*:',t,re.I):continue
        for q,v,fs in lines:
            if re.fullmatch(r'[A-Z0-9-]+',v,re.I) and abs(mid(q).y-mid(r).y)<=max(r.height*.45,2) and -1<=q.x0-r.x1<=max(35,r.width*1.5) and .65<=fs/max(s,.01)<=2.2:
                opts.append((q.x0-r.x1,v))
    if opts:
        opts.sort();return opts[0][1] if len(opts)==1 or opts[1][0]-opts[0][0]>1 else previous
    return previous

def grid_spans(page):
    """Cluster long horizontal grid lines by endpoints and near-identical y."""
    raw=[]; minimum=max(45,page.rect.width*.04)
    def line(a,b):
        a=a*page.rotation_matrix;b=b*page.rotation_matrix
        if abs(a.y-b.y)<=.45 and abs(a.x-b.x)>=minimum:
            raw.append((min(a.x,b.x),max(a.x,b.x),(a.y+b.y)/2))
    for d in cached_drawings(page,):
        if d.get('type')=='f' or qc_color(d.get('color')) and abs((d.get('width') or 0)-1.5)<.06:continue
        for it in d['items']:
            if it[0]=='l':line(it[1],it[2])
            elif it[0] in ('re','qu'):
                r=it[1]; pts=[r.tl,r.tr,r.br,r.bl,r.tl] if it[0]=='re' else [r.ul,r.ur,r.lr,r.ll,r.ul]
                for a,b in zip(pts,pts[1:]):line(a,b)
    tol=max(1.2,min(2.5,page.rect.width*.00075)); clusters=[]; buckets=defaultdict(list)
    for a,b,y in sorted(raw):
        key=(round(a/tol),round(b/tol)); near=[]
        for i in (-1,0,1):
            for j in (-1,0,1):
                near.extend(buckets.get((key[0]+i,key[1]+j),[]))
        opts=[k for k in near if abs(clusters[k][0]-a)<=tol and abs(clusters[k][1]-b)<=tol]
        if opts:clusters[min(opts,key=lambda k:abs(clusters[k][0]-a)+abs(clusters[k][1]-b))][2].append(y)
        else:buckets[key].append(len(clusters));clusters.append([a,b,[y]])
    for a,b,ys in clusters:
        bands=[]
        for y in sorted(ys):
            if not bands or y-bands[-1][-1]>max(.9,tol*.6):bands.append([y])
            else:bands[-1].append(y)
        yy=[statistics.median(g) for g in bands]
        if len(yy)>=3:yield a,b,yy

@measured
def recover_tables(page):
    """Return independently recovered compact category bands, with evidence.
    Category heading must be in a grid band. Each subsequent band needs exactly
    one aligned code in the first column plus descriptive content to the right.
    An empty/non-code band stops recovery; it is never bridged.
    """
    lines=native_lines(page); heads=[(r,CAT[norm(t)],t) for r,t,_ in lines if norm(t) in CAT]
    if not heads:return []
    words=[(pdf.Rect(w[:4])*page.rotation_matrix,w[4]) for w in {(tuple(round(v,2) for v in w[:4]),w[4]):w for w in cached_text(page,'words')}.values()]
    result=[]
    for x0,x1,ys in grid_spans(page):
        width=x1-x0
        hs=[(r,cat,t) for r,cat,t in heads if x0-1<=mid(r).x<=x0+width*.33 and ys[0]-1<=mid(r).y<=ys[-1]+1]
        if not hs:continue
        for j,(top,bot) in enumerate(zip(ys,ys[1:])):
            hh=[(r,cat,t) for r,cat,t in hs if top<=mid(r).y<=bot and r.height<=2.2*(bot-top)]
            if not hh:continue
            cats={cat for _,cat,_ in hh}
            # MATL/MATERIAL and HDWE/HARDWARE are equivalent header aliases.
            if len(cats)!=1:continue
            cat=next(iter(cats)); h=max(hh,key=lambda q:q[0].x0)[0]
            if bot-top>max(h.height*4,40):continue
            rows=[]; first_x=None; end=bot; uncertain=False; heights=[]
            for a,b in zip(ys[j+1:],ys[j+2:]):
                if b-a>max((statistics.median(heights)*2.5 if heights else (bot-top)*1.8),h.height*3.5) or b-a<2:break
                # Another category or out-of-scope heading stops this table.
                if any(a<=mid(r).y<b and x0-1<=mid(r).x<=x1+1 and (norm(t) in CAT or OUTSIDE.fullmatch(norm(t))) for r,t,_ in lines):break
                band=[(r,t) for r,t in words if a<=mid(r).y<b and x0-1<=mid(r).x<=x1+1]
                labels=[(r,norm(t)) for r,t in band if CODE.fullmatch(norm(t)) and mid(r).x<=x0+width*.15]
                # Same-row duplicated PDF words at near-identical positions are harmless.
                uniq=[]
                for r,t in labels:
                    if not any(t==v and abs(mid(r)-mid(q))<max(1,r.height*.2) for q,v in uniq):uniq.append((r,t))
                labels=uniq
                if len(labels)!=1:
                    if labels:uncertain=True
                    break
                r,code=labels[0]
                if first_x is not None and abs(mid(r).x-first_x)>max(r.height,4):uncertain=True;break
                desc=[(q,t) for q,t in band if q.x0>r.x1+1 and not re.fullmatch(r'(?:X|\d+)',t,re.I) and not re.match(r'^(?:REVIEW REQUIRED|UNUSED TAG|UNSCHEDULED TAG)$',t,re.I)]
                # Native lines give description order and prevent inserted QC labels from
                # contaminating it when testing on a previously annotated PDF.
                desc_lines=[(q,t) for q,t,_ in lines if a<=mid(q).y<b and q.x0>r.x1+1 and mid(q).x<=x1+1 and not re.fullmatch(r'(?:X|\d+)',t,re.I)]
                description=' '.join(t for q,t in sorted(desc_lines,key=lambda k:(round(mid(k[0]).y/max(r.height,1)),k[0].x0))) or ' '.join(t for q,t in sorted(desc,key=lambda k:k[0].x0))
                if not description or not re.search(r'[A-Z]',description,re.I):uncertain=True;break
                first_x=mid(r).x if first_x is None else first_x
                heights.append(b-a);end=b
                scope='PARTIAL_OR_UNCERTAIN' if 'BY OTHERS' in description.upper() else 'UNSPECIFIED'
                rows.append(dict(label=code,description=description,label_bbox=bbox(r),scope=scope,applicability_evidence=[m.group(0) for m in re.finditer(r'ONLY USED IN BUILDING\s+\w+|MRI ROOM ONLY|FOR PULLOUTS TRASH ONLY',description,re.I)],status='EXTRACTED',source='HEADER_GRID'))
            if not rows:continue
            result.append(dict(category=cat,title=cat,bbox=bbox(pdf.Rect(x0,top,x1,end)),rows=rows,source='HEADER_GRID',method='independent_header_grid',status='REVIEW' if uncertain else 'EXTRACTED',evidence={'header':bbox(h),'row_bands':len(rows),'ambiguous_termination':uncertain}))
    # Prefer the most complete physical band and suppress duplicate geometries.
    selected=[]
    for t in sorted(result,key=lambda t:(-len(t['rows']),t['status']!='EXTRACTED',pdf.Rect(t['bbox']).get_area())):
        ids={(r['label'],tuple(round(x,0) for x in r['label_bbox'])) for r in t['rows']}
        if any(t['category']==q['category'] and ids & {(r['label'],tuple(round(x,0) for x in r['label_bbox'])) for r in q['rows']} for q in selected):continue
        selected.append(t)
    return sorted(selected,key=lambda t:(t['bbox'][1],t['bbox'][0]))

def merge_tables(existing,recovered):
    """Keep old rows outside recovered bands; deduplicate only physical rows.
    New geometry wins at matching locations, including category transitions.
    """
    def covered(row):
        if not row.get('label_bbox'):return False
        q=pdf.Rect(row['label_bbox']);code=norm(row.get('label',''))
        return any(code==r['label'] and (pdf.Rect(r['label_bbox']).intersects(q) or abs(mid(pdf.Rect(r['label_bbox']))-mid(q))<=2) for t in recovered for r in t['rows'])
    out=[]
    for t in existing:
        if t['category'] not in ('MATERIAL','MATERIALS','FINISH','FINISHES','HARDWARE'):out.append(t);continue
        rows=[r for r in t['rows'] if not covered(r)]
        if rows:out.append(dict(t,rows=rows))
    return out+recovered

def note_context(page,candidate):
    """Positive evidence for a non-graphical descriptive note, not mere absence
    of an enclosure. Standalone code, broken polygon and split text stay REVIEW.
    """
    if candidate.get('polygon') or candidate.get('shape_match')!='SHAPE_UNVERIFIED':return None
    q=pdf.Rect(candidate['bbox']);code=norm(candidate['tag'])
    for r,t,_ in native_lines(page):
        if not r.contains(mid(q)) or not r.intersects(q):continue
        text=norm(t)
        if text==code:continue
        m=re.search(r'(?<![A-Z0-9_.-])'+re.escape(code)+r'(?![A-Z0-9_.-])',text)
        if not m:continue
        rest=(text[:m.start()]+' '+text[m.end():]).strip(' -:;(),./')
        if CODE.fullmatch(rest) or not re.search(r'\b[A-Z]{3,}\b',rest):continue
        # A note must extend beyond the code box. Never remove an isolated tag
        # solely because adjacent text was grouped by the PDF text layer.
        if r.width<q.width*1.45 or r.height>q.height*2.2:continue
        return {'text':t,'bbox':bbox(r),'reason':'DESCRIPTIVE_NATIVE_TEXT_WITHOUT_ENCLOSURE'}
    return None
