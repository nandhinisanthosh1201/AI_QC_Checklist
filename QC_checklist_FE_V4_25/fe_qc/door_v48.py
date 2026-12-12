"""Conservative door/gate screening before cabinet grouping.
Ambiguous floor-reaching swing faces are held for review, not called doors.
No FE labels or project-specific coordinates are used.
"""
import re
from .validation_v21 import SHELF
from .general_v47 import ID

DOOR = re.compile(r'\b(?:DOOR|GATE)\s*(?:BY OTHERS|B/O)\b|\b(?:PASSAGE|ENTRY|ACCESS|ROOM|RECEPTION|SWING)\s+(?:DOOR|GATE)\b|\b(?:DOOR|GATE)\s+(?:LEAF|JAMB|FRAME|THRESHOLD)\b', re.I)
CABINET = re.compile(r'\b(?:CABINET|CASEWORK|DRAWER|CUPBOARD|PANTRY)\b', re.I)
DOOR_HARDWARE = re.compile(r'\b(?:FLOOR SPRING|DOOR CLOSER|PANIC BAR|PANIC DEVICE|GATE LATCH|DOOR JAMB|DOOR FRAME|DOOR THRESHOLD|PIVOT HINGE)\b', re.I)

def local_floor(c, ppi, baselines):
    # A baseline must extend beyond BOTH sides of the candidate; its own
    # bottom edge is not independent floor evidence.
    margin=max(3, 2*ppi)
    return next((b for b in baselines if
        -ppi <= b['y']-c['y1'] <= 1.5*ppi and
        b['x0'] <= c['x0']-margin and b['x1'] >= c['x1']+margin), None)

def screen(cells, ppi, floor_y, baselines=()):
    results=[]
    for c in cells.values():
        if c.get('kind') not in ('CABINET','UNKNOWN','OPEN'): continue
        txt=c.get('text','')
        explicit=bool(DOOR.search(txt) or DOOR_HARDWARE.search(txt)) and not CABINET.search(txt)
        if explicit:
            decision='EXCLUDED_DOOR'; reason='Local door/gate label or door-specific hardware'
        else:
            if c.get('kind')!='CABINET' or ppi<=0: continue
            w,h=c.get('w_in',0),c.get('h_in',0)
            gap=(floor_y-c['y1'])/ppi
            baseline=local_floor(c,ppi,baselines)
            if baseline is not None: gap=(baseline['y']-c['y1'])/ppi
            swing=c.get('vector_swing') or (c.get('diag_pos',0)>0 and c.get('diag_neg',0)>0)
            support=bool(SHELF.search(txt) or CABINET.search(txt) or ID.search(txt))
            if not (swing and 18<=w<=60 and 24<=h<=100 and -1.0<=gap<=1.5 and not support): continue
            decision='DOOR_OR_CABINET_REVIEW'; reason='Floor-reaching swing face without independent cabinet evidence; possible passage door or millwork gate'
        c.update(kind='UNKNOWN', reason='V4.10 '+reason, door_screen=decision)
        results.append(dict(cell_id=c['id'],decision=decision,reason=reason,bbox_px=[c.get(k) for k in ('x0','y0','x1','y1')]))
    return results
