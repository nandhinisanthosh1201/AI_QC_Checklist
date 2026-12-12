"""Separate door classification from FE eligibility and rendering.
A local baseline plus adjacent repetitive panel geometry supports a reception
swing-gate interpretation; this is a heuristic, not a verified door schedule.
Unresolved door candidates remain separate from cabinet FE checks.
"""
import numpy as np
import cv2
from .door_v48 import screen as legacy_screen, local_floor


def adjacent_panel_pattern(c, img):
    if img is None: return False
    x0,y0,x1,y1=(int(c[k]) for k in ('x0','y0','x1','y1'))
    w,h=x1-x0,y1-y0
    if w<20 or h<20: return False
    gray=cv2.cvtColor(img,cv2.COLOR_BGR2GRAY) if img.ndim==3 else img
    a,b=max(0,y0+h//10),min(gray.shape[0],y1-h//10)
    for l,r in ((max(0,x0-int(1.5*w)),x0),(x1,min(gray.shape[1],x1+int(1.5*w)))):
        if r-l<w//2 or b-a<10: continue
        vertical=(gray[a:b,l:r]<155).mean(axis=0)>.65
        transitions=np.count_nonzero(vertical[1:] & ~vertical[:-1])
        if .18<=vertical.mean()<=.85 and transitions>=max(8,int(w*.08)):
            return True
    return False


def screen(cells, ppi, floor_y, baselines=(), img=None):
    out=legacy_screen(cells,ppi,floor_y,baselines)
    for d in out:
        c=cells[d['cell_id']]
        if d['decision']=='EXCLUDED_DOOR':
            c['kind']='DOOR'
        elif local_floor(c,ppi,baselines) is not None and adjacent_panel_pattern(c,img):
            d.update(decision='EXCLUDED_GATE',reason='Probable reception gate: local floor-reaching swing face, adjacent repetitive panel geometry, no independent cabinet evidence')
            c['kind']='DOOR'
        else:
            c['kind']='DOOR_CANDIDATE'
        c.update(door_screen=d['decision'],reason='V4.11 '+d['reason'])
    return out
