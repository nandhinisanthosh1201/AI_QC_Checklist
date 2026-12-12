"""Recover tight closed native-vector enclosures around known tag text.
Spatial indexing, local masks and bounded crops avoid page-wide contour scans.
No inferred closing edge: only enclosed background components are accepted.
"""
from page_cache import text as cached_text, drawings as cached_drawings, scoped
import collections, math
import numpy as np
import cv2
import pymupdf as pdf

class NativeEnclosures:
    def __init__(self,page):
        self.grid=collections.defaultdict(list); self.step=48; m=page.rotation_matrix
        self.words=[(pdf.Rect(w[:4])*m,w[4]) for w in cached_text(page,'words')]
        for path in cached_drawings(page,):
            color=path.get('color'); width=path.get('width') or 0
            if not color:continue
            if abs(width-1.5)<.05 and any(max(abs(a-b) for a,b in zip(color,c))<.015 for c in ((.95,.75,0),(1,0,0),(1,.45,0))):continue
            for it in path['items']:
                typ=it[0]
                if typ=='l': pts=[it[1]*m,it[2]*m]
                elif typ=='re':
                    r=it[1];pts=[v*m for v in (r.tl,r.tr,r.br,r.bl,r.tl)]
                elif typ=='qu':
                    r=it[1];pts=[v*m for v in (r.ul,r.ur,r.lr,r.ll,r.ul)]
                elif typ=='c':
                    a,b,c,d=[v*m for v in it[1:5]];pts=[a*(1-u)**3+b*(3*u*(1-u)**2)+c*(3*u*u*(1-u))+d*u**3 for u in np.linspace(0,1,17)]
                else:continue
                for a,b in zip(pts,pts[1:]):
                    if abs(a-b)>180:continue
                    seg=(a.x,a.y,b.x,b.y)
                    for x in range(math.floor(min(a.x,b.x)/self.step),math.floor(max(a.x,b.x)/self.step)+1):
                        for y in range(math.floor(min(a.y,b.y)/self.step),math.floor(max(a.y,b.y)/self.step)+1):self.grid[x,y].append(seg)
    def recover(self,bbox):
        q=pdf.Rect(bbox); w,h=q.width,q.height
        if min(w,h)<1 or max(w,h)>100:return None
        r=q+(-max(8,w*.7),-max(6,h),max(8,w*.7),max(6,h)); scale=5
        mask=np.zeros((int(r.height*scale)+2,int(r.width*scale)+2),np.uint8)
        def pt(x,y):return (round((x-r.x0)*scale),round((y-r.y0)*scale))
        segs=set()
        for x in range(math.floor(r.x0/self.step),math.floor(r.x1/self.step)+1):
            for y in range(math.floor(r.y0/self.step),math.floor(r.y1/self.step)+1):segs.update(self.grid.get((x,y),()))
        for a,b,c,d in segs:cv2.line(mask,pt(a,b),pt(c,d),255,2)
        contours,hier=cv2.findContours(mask,cv2.RETR_CCOMP,cv2.CHAIN_APPROX_SIMPLE)
        if hier is None:return None
        opts=[]
        for i,c in enumerate(contours):
            if hier[0][i][3]<0:continue # only holes bounded by actual vector strokes
            poly=cv2.approxPolyDP(c,1.2,True).reshape(-1,2).astype(np.float32)/scale+[r.x0,r.y0]
            poly=poly.astype(np.float32)
            if not 4<=len(poly)<=64:continue
            if any(cv2.pointPolygonTest(poly,(v.x,v.y),True)<-.8 for v in (q.tl,q.tr,q.br,q.bl)):continue
            x0,y0=poly.min(0);x1,y1=poly.max(0);b=pdf.Rect(float(x0),float(y0),float(x1),float(y1))
            area=abs(cv2.contourArea(poly))
            if not .15<=q.get_area()/max(area,.01)<=1.2 or b.width>max(w*2.8,w+8) or b.height>max(h*2.8,h+8):continue
            if area/max(b.get_area(),.01)<.68:continue
            if any(b.contains((z.tl+z.br)*.5) and not q.intersects(z) for z,_ in self.words):continue
            opts.append((area,poly,b))
        if not opts:return None
        _,poly,b=min(opts,key=lambda z:z[0]);return poly.tolist(),list(b)

def refine_page(page,info):
    pending=[t for t in info.get('candidates',[]) if t.get('status')=='KNOWN_TAG_CANDIDATE' and t.get('shape_match') in ('SHAPE_UNVERIFIED','SHAPE_MISMATCH') and not t.get('polygon')]
    if not pending:return 0
    engine=NativeEnclosures(page);count=0
    for t in pending:
        hit=engine.recover(t['bbox'])
        if hit:
            t['polygon'],t['shape_bbox']=hit;t['shape']='native_reconstructed';t['geometry_evidence']='CLOSED_NATIVE_VECTOR_HOLE';count+=1
    return count
