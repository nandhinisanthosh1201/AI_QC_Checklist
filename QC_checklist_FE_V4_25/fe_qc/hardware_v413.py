"""Native-text hardware schedule and local leader association for swing gates.
No project identifiers, specific tag numbers or FE tags are used.
"""
import math
import re
from .validation_v21 import SHELF

TAG = re.compile(r'H[- ]?\d+(?:\.\d+)*', re.I)
DOOR_HARDWARE = re.compile(r'\b(?:DOUBLE[ -]ACTING\s+(?:SPRING\s+)?HINGE|FLOOR\s+SPRING|PANIC\s+(?:BAR|DEVICE)|DOOR\s+CLOSER|GATE\s+LATCH)\b', re.I)


def schedule_refs(texts):
    """Find description rows and their nearest same-row hardware tag to the left."""
    tags = [t for t in texts if TAG.fullmatch(t.text.strip())]
    rows = []
    for t in texts:
        if not DOOR_HARDWARE.search(t.text):
            continue
        h = max(1, t.y1-t.y0)
        candidates = [q for q in tags if abs(q.cy-t.cy)<=.7*h and 0<=t.x0-q.x1<=12*h]
        if candidates:
            q = min(candidates, key=lambda q: t.x0-q.x1)
            rows.append(dict(tag=q.text.strip().upper(), description=t.text, cx=q.cx, cy=q.cy))
        else:
            m = TAG.match(t.text.strip())
            if m: rows.append(dict(tag=m.group().upper(), description=t.text, cx=t.cx, cy=t.cy))
    # Only accept consistent descriptions; schedule positions are not callouts.
    return rows


def leader_hits(t, segments, cells, ppi):
    """Trace short connected solid segments from a callout to a swing face edge."""
    if ppi<=0: return set()
    snap=max(2, .8*ppi)
    def near_label(p):
        return t.x0-4*ppi<=p[0]<=t.x1+4*ppi and t.y0-ppi<=p[1]<=t.y1+ppi
    def nearby(p): return abs(p[0]-t.cx)<=24*ppi and abs(p[1]-t.cy)<=24*ppi
    edges=[(a,b) for a,b,d,g,w in segments if not d and g<=.45 and nearby(a) and nearby(b) and .3*ppi<=math.dist(a,b)<=14*ppi]
    queue=[]
    for i,(a,b) in enumerate(edges):
        for start,end in ((a,b),(b,a)):
            if near_label(start) and not near_label(end):
                queue.append((end,math.dist(start,end),1,abs(start[0]-end[0])>snap and abs(start[1]-end[1])>snap,i))
    hits=set(); seen=set()
    while queue:
        p,length,depth,diagonal,i=queue.pop()
        key=(i,round(p[0]),round(p[1]),diagonal,depth)
        if key in seen or length>24*ppi: continue
        seen.add(key)
        if diagonal and not near_label(p):
            for c in cells.values():
                if c.get('kind') not in ('CABINET','UNKNOWN','DOOR_CANDIDATE'): continue
                if not (c.get('vector_swing') or (c.get('diag_pos',0)>0 and c.get('diag_neg',0)>0)): continue
                if SHELF.search(c.get('text','')) or re.search(r'\bDRAWER\b',c.get('text',''),re.I): continue
                if min(abs(p[0]-c['x0']),abs(p[0]-c['x1']))<=1.25*ppi and c['y0']-ppi<=p[1]<=c['y1']+ppi:
                    hits.add(c['id'])
        if depth>=5: continue
        for j,(a,b) in enumerate(edges):
            if j==i: continue
            for start,end in ((a,b),(b,a)):
                if math.dist(start,p)<=snap:
                    queue.append((end,length+math.dist(start,end),depth+1,diagonal or (abs(start[0]-end[0])>snap and abs(start[1]-end[1])>snap),j))
    return hits


def screen(cells,texts,segments,ppi,rows):
    out=[]
    for t in texts:
        tag=t.text.strip().upper()
        matches=[r for r in rows if r['tag']==tag]
        if not matches: continue
        if any(math.dist((t.cx,t.cy),(r['cx'],r['cy']))<=2 for r in matches): continue
        hits=leader_hits(t,segments,cells,ppi)
        if len(hits)!=1: continue
        cid=next(iter(hits)); c=cells[cid]
        reason='Door-specific hardware schedule and connected leader to swing face'
        c.update(kind='DOOR',reason='V4.13 '+reason,door_screen='EXCLUDED_DOOR')
        out.append(dict(cell_id=cid,decision='EXCLUDED_DOOR',reason=reason,hardware_tag=tag,hardware_description=matches[0]['description'],bbox_px=[c[k] for k in ('x0','y0','x1','y1')]))
    return out
