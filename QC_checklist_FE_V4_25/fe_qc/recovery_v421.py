"""Orientation-neutral recovery of simple faces and drawer banks from native geometry.
FE tags are never used as component evidence.
"""
from .general_v47 import ID, FINISH
from .validation_v21 import EXCLUDE

def recover_faces(cells, segments, ppi):
    if ppi<=0:return []
    seeds=[c for c in cells.values() if c['kind']=='CABINET']
    recovered=[]
    for c in cells.values():
        if c['kind']!='UNKNOWN' or c.get('touches_border') or c.get('door_screen') or EXCLUDE.search(c.get('text','')):continue
        if not (10<=c['w_in']<=60 and 12<=c['h_in']<=48):continue
        l,t,r,b=[c[k] for k in ('x0','y0','x1','y1')]
        aligned=any(abs(s['x0']-l)<=.8*ppi and abs(s['x1']-r)<=.8*ppi and min(abs(s['y0']-b),abs(t-s['y1']))<=1.5*ppi for s in seeds)
        if not aligned:continue
        pull=any(not d and g<=.65 and abs(a[0]-z[0])<=.15*ppi and 2*ppi<=abs(a[1]-z[1])<=15*ppi and l+.5*ppi<a[0]<r-.5*ppi and t+.5*ppi<min(a[1],z[1]) and max(a[1],z[1])<b-.5*ppi for a,z,d,g,w in segments)
        if not pull or ID.search(c.get('text','')) or not FINISH.search(c.get('text','')):continue
        c.update(kind='CABINET',reason='V4.21 aligned enclosure and native internal pull with finish or component identifier')
        recovered.append(c['id'])
    return recovered
