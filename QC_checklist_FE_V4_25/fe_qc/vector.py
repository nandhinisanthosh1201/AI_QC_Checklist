"""Native PDF primitives, projected into the existing pixel-coordinate QC interface."""
import math, re
import cv2
import numpy as np
from .ocr import Text


def extract(page, pix, scale):
    import fitz
    def xy(p):
        p = fitz.Point(p) * page.rotation_matrix
        return (p.x * scale - pix.x, p.y * scale - pix.y)
    texts = []
    for b in page.get_text('dict')['blocks']:
        for line in b.get('lines', []):
            s = ' '.join(t['text'] for t in line['spans']).strip()
            r = fitz.Rect(line['bbox']) * page.rotation_matrix
            if s:
                t = Text(s, 1.0, r.x0*scale-pix.x, r.y0*scale-pix.y, r.x1*scale-pix.x, r.y1*scale-pix.y)
                if 0 <= t.cx < pix.width and 0 <= t.cy < pix.height: texts.append(t)
    # Recover standalone FE words even when a PDF line contains multiple labels.
    from .fe_detect import is_fe_text
    for w in page.get_text('words'):
        if not is_fe_text(w[4]): continue
        r = fitz.Rect(w[:4]) * page.rotation_matrix
        t = Text(w[4], 1.0, r.x0*scale-pix.x, r.y0*scale-pix.y, r.x1*scale-pix.x, r.y1*scale-pix.y)
        if not any(is_fe_text(q.text) and abs(q.cx-t.cx)<3 and abs(q.cy-t.cy)<3 for q in texts):
            texts.append(t)
    segments = []
    for d in page.get_drawings():
        color = d.get('color')
        if not color or len(color)!=3 or max(color)-min(color)>.12 or sum(color)/3>.75: continue
        dashed = bool(re.search(r'\[\s*\d', d.get('dashes') or ''))
        def add(a,b):
            a,b=xy(a),xy(b)
            if max(a[0],b[0])<0 or min(a[0],b[0])>=pix.width or max(a[1],b[1])<0 or min(a[1],b[1])>=pix.height: return
            segments.append((a,b,dashed,float(sum(color)/3),float(d.get('width') or .3)*scale))
        for item in d['items']:
            if item[0]=='l': add(item[1],item[2])
            elif item[0]=='re':
                r=item[1]; pts=[r.tl,r.tr,r.br,r.bl];
                for a,b in zip(pts,pts[1:]+pts[:1]): add(a,b)
    return texts, segments


def masks(segments, shape, region, ppi=None):
    h=np.zeros(shape[:2],np.uint8); v=h.copy()
    min_len=max(8, (ppi or 3.4)*2)
    for a,b,dashed,gray,width in segments:
        if dashed: continue
        dx,dy=b[0]-a[0],b[1]-a[1]
        if abs(dx)>=min_len and abs(dy)<=max(.6,abs(dx)*.003): dest=h
        elif abs(dy)>=min_len and abs(dx)<=max(.6,abs(dy)*.003): dest=v
        else: continue
        cv2.line(dest,tuple(map(round,a)),tuple(map(round,b)),255,max(1,min(5,round(width))))
    x0,y0,x1,y1=region
    for m in (h,v):
        m[:y0]=0; m[y1:]=0; m[:,:x0]=0; m[:,x1:]=0
    return h,v


def swing_evidence(segments, cells, lab):
    """Opposite diagonal slopes with shared apex and endpoints near a cell boundary."""
    grouped={}
    for a,b,dashed,gray,width in segments:
        dx,dy=b[0]-a[0],b[1]-a[1]
        if min(abs(dx),abs(dy))<3 or not .15<=abs(dy/dx)<=6: continue
        x,y=map(round,((a[0]+b[0])/2,(a[1]+b[1])/2))
        if 0<=y<lab.shape[0] and 0<=x<lab.shape[1]:
            cid=int(lab[y,x]);
            if cid in cells: grouped.setdefault(cid,[]).append((a,b,dx*dy>0))
    for cid,c in cells.items():
        c['vector_swing']=False
        w=c['x1']-c['x0']; h=c['y1']-c['y0']; tol=max(3,.10*min(w,h))
        def edge(p): return min(abs(p[0]-c['x0']),abs(p[0]-c['x1']),abs(p[1]-c['y0']),abs(p[1]-c['y1']))<=tol
        ss=grouped.get(cid,[])
        for a,b,s in ss:
            if c['vector_swing']: break
            for d,e,t in ss:
                if s==t: continue
                for p,q in ((a,b),(b,a)):
                    for r,u in ((d,e),(e,d)):
                        if math.dist(p,r)<=tol and edge(q) and edge(u) and math.dist(q,u)>=.35*min(w,h) and math.dist(p,q)>=.35*min(w,h) and math.dist(r,u)>=.35*min(w,h): c['vector_swing']=True
