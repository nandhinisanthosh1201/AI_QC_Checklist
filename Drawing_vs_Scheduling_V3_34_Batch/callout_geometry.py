"""Independent native-vector gate for circle + dark triangular pointer."""
from page_cache import text as cached_text, drawings as cached_drawings, scoped
import math
import numpy as np
import pymupdf as pdf
from legacy_drawing import get_display_drawings

def hull(points):
    pts=sorted(set(points))
    def cross(a,b,c):return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])
    def half(seq):
        h=[]
        for p in seq:
            while len(h)>1 and cross(h[-2],h[-1],p)<=0:h.pop()
            h.append(p)
        return h
    return half(pts)[:-1]+half(reversed(pts))[:-1]

def triangle(path,c,d):
    fill=path.get('fill')
    if not fill or max(fill)>.35 or (path.get('fill_opacity') or 0)<.5:return False
    pts=[(float(p.x),float(p.y)) for i in path['items'] if i[0] in ('l','c') for p in (i[1],i[-1])]
    h=hull(pts)
    if len(h)<3:return False
    # Remove small hull deviations relative to circle diameter.
    while len(h)>3:
        errs=[]
        for j,b in enumerate(h):
            a,z=h[j-1],h[(j+1)%len(h)]; length=math.dist(a,z)
            errs.append(abs((z[0]-a[0])*(b[1]-a[1])-(z[1]-a[1])*(b[0]-a[0]))/max(length,1e-9))
        k=min(range(len(h)),key=errs.__getitem__)
        if errs[k]>.035*d:return False
        h.pop(k)
    for j,tip in enumerate(h):
        a,b=h[j-1],h[(j+1)%3]; mid=((a[0]+b[0])/2,(a[1]+b[1])/2)
        base=math.dist(a,b); height=math.dist(tip,mid)
        if .9*d<=base<=1.9*d and .48*d<=height<=1.25*d and math.dist(mid,c)<=.23*d and abs(math.dist(tip,a)-math.dist(tip,b))<=.2*d:return (a,b,tip)
    return False

def circle(path,q):
    r=path['rect']; d=(r.width+r.height)/2
    if not d or not .85<=r.width/max(r.height,1e-9)<=1.15:return False
    if not .65<=d/max(q.width,q.height,1e-9)<=1.5 or math.dist(((r.x0+r.x1)/2,(r.y0+r.y1)/2),((q.x0+q.x1)/2,(q.y0+q.y1)/2))>.18*d:return False
    items=path['items']; pts=[p for i in items if i[0] in ('l','c') for p in (i[1],i[-1])]
    if len(pts)<8:return False
    c=((r.x0+r.x1)/2,(r.y0+r.y1)/2)
    return all(abs(math.dist((p.x,p.y),c)-d/2)<.09*d for p in pts) and len({int((math.atan2(p.y-c[1],p.x-c[0])+math.pi)*4/math.pi)%8 for p in pts})>=4

def cutting_line(paths,q,vertices=None,segments=None):
    """Trace collinear stroke segments outward from either triangle base vertex."""
    if vertices is None:return 0.0
    a,b,tip=vertices
    d=(q.width+q.height)/2
    if d<=0:return 0.0
    base=math.dist(a,b)
    if not base:return 0.0
    best=0.0
    for start,end in ((a,b),(b,a)):
        ux,uy=(start[0]-end[0])/base,(start[1]-end[1])/base
        intervals=[]
        tol=.045*d
        if segments is None: segments=line_segments(paths)
        if len(segments):
            pts=segments-np.array(start)
            cross=pts[:,:,0]*uy-pts[:,:,1]*ux
            proj=pts[:,:,0]*ux+pts[:,:,1]*uy
            lo=proj.min(axis=1); hi=proj.max(axis=1)
            ok=(np.abs(cross)<=tol).all(axis=1)&(hi>0)&(lo>=-.30*d)
            intervals=list(zip(lo[ok],hi[ok]))
        reach=0.0
        for lo,hi in sorted(intervals):
            if lo>reach+tol:break
            reach=max(reach,hi)
        if reach>=1.5*d:best=max(best,reach/d)
    return best

def line_segments(paths):
    return np.asarray([[(i[1].x,i[1].y),(i[2].x,i[2].y)] for p in paths if p.get('type')!='f' for i in p['items'] if i[0]=='l'],dtype=float).reshape(-1,2,2)

def detail_leader(segments,c,d):
    if not len(segments): return False
    distances=np.linalg.norm(segments-np.asarray(c),axis=2)
    near=distances.min(axis=1); far=distances.max(axis=1)
    return bool(((abs(near-d/2)<=.08*d)&(far>=.65*d)&(far-near>=.12*d)).any())

def sheet_name(page, info):
    # Prefer the extracted sheet index description. Otherwise use a title
    # block immediately above the confirmed printed sheet identifier.
    desc=str(info.get('index_description') or '').strip()
    if desc and desc not in ('-', '--'): return desc
    blocks=[]
    for b in cached_text(page,'blocks'):
        if len(b)<7 or b[6]!=0: continue
        r=pdf.Rect(b[:4])*page.rotation_matrix
        label=' '.join(x.strip() for x in b[4].splitlines() if x.strip() and x.strip()!='-')
        if label and r.x0>=page.rect.width*.88: blocks.append((r,label))
    sid=str(info.get('sheet_id') or '').upper()
    anchors=[r for r,t in blocks if t.upper()==sid and r.y0>page.rect.height*.7]
    if len(anchors)!=1: return None
    anchor=anchors[0]
    candidates=[(r,t) for r,t in blocks if r.y1<=anchor.y0 and anchor.y0-r.y1<=page.rect.height*.06 and any(c.isalpha() for c in t) and not any(x in t.upper() for x in ('JOB #','MOD #','REV:','REL:','SITE ADDRESS','ZIP','ISSUE','RELEASES'))]
    if not candidates: return None
    candidates.sort(key=lambda item:anchor.y0-item[0].y1)
    return candidates[0][1]

@scoped
def mark_geometry(data,source):
    with pdf.open(source) as doc:
        if len(doc)!=len(data['pages']):raise ValueError('PDF/extraction page count mismatch')
        for page,info in zip(doc,data['pages']):
            info['v330_sheet_name']=sheet_name(page,info)
            refs=info.get('references',[])
            if not refs:continue
            paths=get_display_drawings(page)
            segments=line_segments(paths)
            boxes=np.asarray([list(p['rect']) for p in paths],dtype=float).reshape(-1,4)
            sizes=np.maximum(boxes[:,2]-boxes[:,0],boxes[:,3]-boxes[:,1])
            for ref in refs:
                ref['v318_callout_geometry']=False
                ref['v319_kind']='UNCLASSIFIED'
                if not ref.get('bbox'):continue
                q=pdf.Rect(ref['bbox']); ids=np.flatnonzero((boxes[:,0]<q.x1)&(boxes[:,2]>q.x0)&(boxes[:,1]<q.y1)&(boxes[:,3]>q.y0)&(sizes<=2.5*max(q.width,q.height))); near=[paths[i] for i in ids if paths[i]['rect'].intersects(q)]
                for p in near:
                    if not circle(p,q):continue
                    r=p['rect']; c=((r.x0+r.x1)/2,(r.y0+r.y1)/2); d=(r.width+r.height)/2
                    vertices=next((v for t in near if (v:=triangle(t,c,d))),None)
                    if vertices:
                        ref['v318_callout_geometry']=True
                        ratio=cutting_line(paths,r,vertices,segments)
                        ref['v319_cut_ratio']=ratio
                        ref['v319_kind']='SECTION_BUBBLE' if ratio else 'CALLOUT_BUBBLE'
                        break
                    elif detail_leader(segments,c,d):
                        ref['v319_kind']='DETAIL_BUBBLE'
                        break
    data['v318_geometry_verified']=True
    return data
