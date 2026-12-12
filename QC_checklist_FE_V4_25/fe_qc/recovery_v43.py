"""Tag-independent fallback view crops and conservative cabinet recovery."""
import cv2
import numpy as np
from .validation_v21 import eligible
from .validation_v26 import pulls

def fallback_region(img, view, views):
    H,W=img.shape[:2]; t=view.get('title_bbox')
    if not t: return None
    x,y,x1,y1=t; cx=(x+x1)/2
    peers=[v['title_bbox'] for v in views if v is not view and v.get('title_bbox')]
    same=[p for p in peers if abs(p[1]-y)<.12*H]
    left=max([0]+[int((p[0]+x)/2) for p in same if p[0]<x-.08*W]); right=min([int(.94*W)]+[int((p[0]+x)/2) for p in same if p[0]>x+.08*W])
    top=max([0]+[int(p[3]+.02*H) for p in peers if p[3]<y-.18*H and left<=p[0]<right]); bottom=min(H,int(y+.015*H))
    if right-left<.08*W or bottom-top<.08*H:return None
    return [left,top,right,bottom]

def recover(cells, segments, ppi, floor):
    recovered=[]
    for c in cells.values():
        if c['kind']!='UNKNOWN' or not eligible(c) or c.get('original_kind')!='CABINET':continue
        if not (8<=c['w_in']<=48 and 12<=c['h_in']<=48):continue
        if not 0<=floor-c['y1']<=36*ppi:continue
        if pulls(c,segments,ppi):
            c.update(kind='CABINET',reason='V4.3 enclosed cabinet candidate with paired native pull lines')
            recovered.append(c['id'])
    return recovered
