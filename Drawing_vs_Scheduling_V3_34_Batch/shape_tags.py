"""Schedule-derived native contour matching in display coordinates."""
from page_cache import text as cached_text, drawings as cached_drawings, scoped
import re
from collections import defaultdict
import numpy as np
import cv2
import pymupdf as pdf

def polygons(page, dynamic=False):
    m=page.rotation_matrix
    for path in cached_drawings(page,):
        # Ignore our own previous QC rectangles; never use them as templates.
        color=path.get('color'); width=path.get('width') or 0
        if color and abs(width-1.5)<.05 and any(max(abs(a-b) for a,b in zip(color,c))<.015 for c in ((.95,.75,0),(1,0,0),(1,.45,0))):continue
        r=path['rect']*m
        if min(r.width,r.height)<3 or max(r.width,r.height)>180:continue
        chain=[]
        def emit(points,closed=False):
            if len(points)<3:return None
            a=np.array([[p.x,p.y] for p in points],dtype=np.float32)
            if np.linalg.norm(a[0]-a[-1])>0.6 and not closed:return None
            if np.linalg.norm(a[0]-a[-1])<=0.6:a=a[:-1]
            if len(a)<3:return None
            a=cv2.approxPolyDP(a,0.18,True).reshape(-1,2)
            if dynamic:
                if not 3<=len(a)<=64 or abs(cv2.contourArea(a))<5:return None
                return a, f"polygon_{len(a)}"
            if len(a) not in (4,6,8) or not cv2.isContourConvex(a):return None
            e=np.roll(a,-1,axis=0)-a; lengths=np.linalg.norm(e,axis=1)
            if min(lengths)<0.4:return None
            cos=np.sum(e*np.roll(e,-1,axis=0),axis=1)/(lengths*np.roll(lengths,-1))
            if len(a)==4 and max(abs(cos))>0.18:return None
            if len(a)==8 and (min(cos)<0.25 or max(cos)>0.95):return None
            if len(a)==6 and (sum(abs(cos)<.18)!=2 or sum((cos>.25)&(cos<.95))!=4):return None
            return a, {4:'rectangle',6:'hexagon',8:'octagon'}[len(a)]
        for item in path['items']:
            t=item[0]
            if t=='l':
                a,b=item[1]*m,item[2]*m
                if chain and abs(chain[-1]-a)>0.6:
                    z=emit(chain)
                    if z is not None:yield z
                    chain=[]
                if not chain:chain=[a]
                chain.append(b)
                if len(chain)>=4 and abs(chain[0]-chain[-1])<=0.6:
                    z=emit(chain)
                    if z is not None:yield z
                    chain=[]
            elif t=='c' and dynamic:
                a,b,c,d=[pt*m for pt in item[1:5]]
                if chain and abs(chain[-1]-a)>0.6:
                    z=emit(chain)
                    if z is not None:yield z
                    chain=[]
                if not chain:chain=[a]
                for u in np.linspace(0,1,13)[1:]:
                    chain.append(a*((1-u)**3)+b*(3*u*(1-u)**2)+c*(3*u*u*(1-u))+d*(u**3))
                if abs(chain[0]-chain[-1])<=0.6:
                    z=emit(chain)
                    if z is not None:yield z
                    chain=[]
            else:
                z=emit(chain)
                if z is not None:yield z
                chain=[]
                if t=='re':
                    q=item[1]; pts=[q.tl,q.tr,q.br,q.bl]
                elif t=='qu':
                    q=item[1];pts=[q.ul,q.ur,q.lr,q.ll]
                else:continue
                z=emit([p*m for p in pts],True)
                if z is not None:yield z
        z=emit(chain,path.get('closePath',False))
        if z is not None:yield z

def extract_shapes(page,words,exclusions,known,norm,owner,info,library=None,known_categories=None):
    grid=defaultdict(list); step=32
    for w in words:
        r=pdf.Rect(w[:4]); x,y=(r.tl+r.br)*.5
        grid[int(x//step),int(y//step)].append(w)
    candidates=[];seen=set(); library=library or []; known_categories=known_categories or {}
    for poly,typ in polygons(page,dynamic=bool(library)):
        x0,y0=poly.min(axis=0);x1,y1=poly.max(axis=0);r=pdf.Rect(float(x0),float(y0),float(x1),float(y1)); c=(r.tl+r.br)*.5
        if any(q.contains(c) for q in exclusions):continue
        if c.x>page.rect.width*.91 or c.y>page.rect.height*.97:continue
        inside=[]
        for ix in range(int(x0//step),int(x1//step)+1):
            for iy in range(int(y0//step),int(y1//step)+1):
                for w in grid[ix,iy]:
                    q=pdf.Rect(w[:4]); pts=[q.tl,q.tr,q.br,q.bl]
                    if all(cv2.pointPolygonTest(poly,(float(p.x),float(p.y)),True)>=-0.8 for p in pts):inside.append(w)
        if not inside or len(inside)>4:continue
        inside.sort(key=lambda w:(w[5],w[6],w[7])); raw=' '.join(w[4] for w in inside); code=norm(raw)
        if code not in known and not re.fullmatch(r'[A-Z]{1,8}[-_.][A-Z0-9]+(?:[.][A-Z0-9]+)*',code):continue
        if re.match(r'^(REV[-_]|Q[-_]|IN-WALL$|E-MAIL$)',code) or 'WWW.' in code:continue
        q=pdf.Rect(inside[0][:4])
        for w in inside[1:]:q|=pdf.Rect(w[:4])
        if any(e.intersects(q) for e in exclusions):continue
        # Compact enclosure must fit the text, not an entire cabinet or room.
        if q.get_area()/max(r.get_area(),.01)<.12 or r.width>max(q.width*3.5, q.width+8) or r.height>max(q.height*3.5,q.height+8):continue
        cat,match,score=classify(poly,code,library,known_categories,typ)
        if not cat:continue
        key=(code,tuple(round(v,1) for v in q))
        v=owner(info,q)
        candidate=dict(tag=code,raw_text=raw,bbox=list(q),shape_bbox=list(r),polygon=poly.tolist(),view_id=v,shape=typ,category=cat,status='KNOWN_TAG_CANDIDATE' if code in known else 'UNKNOWN_TAG_CANDIDATE',flags=[] if v else ['VIEW_UNASSIGNED'],shape_match=match,shape_score=score)
        if key in seen:
            old=next(c for c in candidates if (c['tag'],tuple(round(z,1) for z in c['bbox']))==key)
            if match=='LEARNED_MATCH' and old['shape_match']!='LEARNED_MATCH':candidates.remove(old)
            else:continue
        seen.add(key);candidates.append(candidate)
    for w in words:
        code=norm(w[4]); cats=known_categories.get(code,set())
        if len(cats)!=1:continue
        q=pdf.Rect(w[:4]); c=(q.tl+q.br)*.5
        if c.x>page.rect.width*.91 or c.y>page.rect.height*.97 or any(e.intersects(q) for e in exclusions):continue
        if any(t['tag']==code and pdf.Rect(t['bbox']).intersects(q) for t in candidates):continue
        v=owner(info,q)
        candidates.append(dict(tag=code,raw_text=w[4],bbox=list(q),shape_bbox=list(q),polygon=[],view_id=v,shape=None,category=next(iter(cats)),status='KNOWN_TAG_CANDIDATE',flags=['SHAPE_UNVERIFIED']+([] if v else ['VIEW_UNASSIGNED']),shape_match='SHAPE_UNVERIFIED',shape_score=None))
    return candidates


def signature(poly):
    # Normalize translation and scale, retain contour for rotation-independent matching.
    a=np.asarray(poly,dtype=np.float32).reshape(-1,2)
    a=a-a.mean(axis=0); a=a/max(float(np.linalg.norm(a,axis=1).max()),1e-6)
    return a.tolist()

def distance(a,b):
    """Compare shape topology, allowing independent X/Y scaling of tag outlines."""
    a=np.asarray(a,dtype=np.float32); b=np.asarray(b,dtype=np.float32)
    if max(len(a),len(b))<=10 and len(a)!=len(b):return 99.
    if abs(len(a)-len(b))>max(2,min(len(a),len(b))*.25):return 99.
    def canonical(x):
        (_, _),(w,h),angle=cv2.minAreaRect(x)
        if min(w,h)<1e-6:return None
        theta=np.deg2rad(angle); rot=np.array([[np.cos(theta),-np.sin(theta)],[np.sin(theta),np.cos(theta)]],dtype=np.float32)
        y=x@rot; y-=y.min(axis=0); y/=np.maximum(np.ptp(y,axis=0),1e-6)
        return y.astype(np.float32)
    # Keep the original similarity test for arbitrary contours and rotations.
    old=float(cv2.matchShapes(a,b,cv2.CONTOURS_MATCH_I1,0))
    def features(x):
        (_, _),(w,h),_=cv2.minAreaRect(x)
        return min(w,h)/max(w,h,1e-6),abs(cv2.contourArea(x))/max(w*h,1e-6)
    fa,fb=features(a),features(b)
    if abs(fa[0]-fb[0])<=.28 and abs(fa[1]-fb[1])<=.20 and old+abs(fa[1]-fb[1])*.5<=.24:return old+abs(fa[1]-fb[1])*.5
    # Affine relaxation only for compact convex contours of identical topology.
    if len(a)!=len(b) or not cv2.isContourConvex(a) or not cv2.isContourConvex(b):return 99.
    x,y=canonical(a),canonical(b)
    if x is None or y is None:return 99.
    if abs(cv2.contourArea(x)-cv2.contourArea(y))>.12:return 99.
    # Compare ordered vertices, allowing cyclic shifts, reflections and 90-degree turns.
    best=99.
    for z in (y,y[:,::-1],1-y,1-y[:,::-1],y*np.array([-1,1])+[1,0],y*np.array([1,-1])+[0,1],y[:,::-1]*np.array([-1,1])+[1,0],y[:,::-1]*np.array([1,-1])+[0,1]):
        for seq in (z,z[::-1]):
            for k in range(len(x)):
                best=min(best,float(np.max(np.linalg.norm(x-np.roll(seq,k,axis=0),axis=1))))
    return best if best<=.18 else 99.

def fallback_type(poly):
    a=np.asarray(poly,dtype=np.float32);e=np.roll(a,-1,axis=0)-a;l=np.linalg.norm(e,axis=1)
    if min(l)<.4 or not cv2.isContourConvex(a):return None
    c=np.sum(e*np.roll(e,-1,axis=0),axis=1)/(l*np.roll(l,-1))
    if len(a)==4 and max(abs(c))<=.18:return 'HARDWARE'
    if len(a)==8 and min(c)>=.25 and max(c)<=.95:return 'MATERIALS'
    if len(a)==6 and sum(abs(c)<.18)==2 and sum((c>.25)&(c<.95))==4:return 'MATERIALS'

def classify(poly,code,library,categories,typ):
    cats=categories.get(code,set()); exact=[r for r in library if r['code']==code]; pool=exact or [r for r in library if not cats or r['category'] in cats]
    sig=signature(poly); unique={(r['category'],tuple(tuple(round(float(x),4) for x in pt) for pt in r['signature'])) for r in pool}; scores=sorted((distance(sig,ref),cat) for cat,ref in unique)
    if scores and scores[0][0]<=.24:
        score,cat=scores[0]
        if any(c!=cat and d<=.24 and d-score<.06 for d,c in scores):return (next(iter(cats)) if len(cats)==1 else cat),'AMBIGUOUS_SHAPE',score
        return cat,'LEARNED_MATCH',score
    fallback=fallback_type(poly)
    if exact or (cats and pool):
        return (next(iter(cats)) if len(cats)==1 else fallback or (exact[0]['category'] if exact else None)),'SHAPE_MISMATCH',None
    if fallback and not any(r['category']==fallback for r in pool):
        if cats and fallback not in cats:return next(iter(cats)) if len(cats)==1 else fallback,'SHAPE_MISMATCH',None
        return fallback,'LEGACY_FALLBACK',None
    return None,'UNRECOGNIZED',None

def learn_shapes(page,info,norm):
    rows=[]
    for t in info['tables']:
        cat='MATERIALS' if t['category'] in ('MATERIAL','MATERIALS','FINISH','FINISHES') else t['category']
        if cat not in ('MATERIALS','HARDWARE'):continue
        for r in t['rows']:
            if r.get('label_bbox') and r.get('label'):rows.append((r,t,cat,pdf.Rect(r['label_bbox'])))
    if not rows:return []
    found={}
    words=[(pdf.Rect(w[:4])*page.rotation_matrix,w[4]) for w in {(tuple(round(float(x),2) for x in w[:4]),w[4]):w for w in cached_text(page,"words")}.values()]
    contours=[]
    for poly,typ in polygons(page,dynamic=True):
        x0,y0=poly.min(axis=0);x1,y1=poly.max(axis=0); b=pdf.Rect(float(x0),float(y0),float(x1),float(y1))
        contours.append((poly,b))
    rectangles=[b for a,b in contours if len(a)==4 and fallback_type(a)=='HARDWARE']
    def joined_cell(b):
        # A closed tag should be independent, not an adjacent ruled grid cell.
        for q in rectangles:
            if q==b:continue
            vertical=min(b.y1,q.y1)-max(b.y0,q.y0)
            horizontal=min(b.x1,q.x1)-max(b.x0,q.x0)
            if (min(abs(b.x0-q.x1),abs(b.x1-q.x0))<.5 and vertical>=.8*min(b.height,q.height)) or (min(abs(b.y0-q.y1),abs(b.y1-q.y0))<.5 and horizontal>=.8*min(b.width,q.width)):return True
        return False
    for poly,b in contours:
        for r,t,cat,q in rows:
            if not b.contains((q.tl+q.br)*.5):continue
            if not all(cv2.pointPolygonTest(poly,(float(pt.x),float(pt.y)),True)>=-.8 for pt in (q.tl,q.tr,q.br,q.bl)):continue
            if q.get_area()/max(b.get_area(),.01)<.12 or b.width>max(q.width*3.5,q.width+8) or b.height>max(q.height*3.5,q.height+8):continue
            # Reject whole table borders and contours enclosing other text.
            tr=pdf.Rect(t['bbox'])
            if b.width>=tr.width*.85 or b.height>=tr.height*.85:continue
            if len(poly)==4 and fallback_type(poly)=='HARDWARE' and joined_cell(b):continue
            # Only accept one scheduled label inside a contour, and no other text.
            if sum(b.contains((z.tl+z.br)*.5) for _,_,_,z in rows)!=1:continue
            if any(b.contains((z.tl+z.br)*.5) and not q.intersects(z) for z,_ in words):continue
            key=(norm(r['label']),cat,tuple(q)); item=dict(code=key[0],category=cat,page=info['page'],bbox=list(b),signature=signature(poly),vertices=len(poly),source='SCHEDULE')
            if key not in found or b.get_area()<pdf.Rect(found[key]['bbox']).get_area():found[key]=item
    return list(found.values())
