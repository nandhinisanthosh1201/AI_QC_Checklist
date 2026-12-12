"""Conservative full-height wall evidence, independent of cabinet tier."""
from .resolve_v40 import _split, _merge_v, features, _exposed_by_note

def reconcile_walls(runs, segments, texts, ppi, floor):
    if not segments or ppi <= 0: return
    hs,vs,ds,swings=_split(segments,ppi)
    for r in runs:
        e=r['eval']
        if r['side'] not in ('left','right') or e['neighbor'] not in ('OPEN','UNKNOWN','WALL_CANDIDATE') or r.get('depth_conflict') or r.get('enclosure'): continue
        f=features(r,hs,vs,ds,swings,texts,ppi,floor)
        if _exposed_by_note(f) or f['notes_beyond'] or f['box_continues']: continue
        x=r['edge_x']; a,b=r['y0'],r['y1']; d=-1 if r['side']=='left' else 1
        # Require a narrow double-line wall extending above the unit and to floor.
        lines=[(q,lo,hi) for q,lo,hi in _merge_v(vs,.15*ppi) if lo<=a-3*ppi and hi>=max(b-.25*ppi,floor-2*ppi)]
        near=[q for q,lo,hi in lines if .05*ppi<d*(q-x)<3*ppi]
        if not any(1*ppi<=d*(z-q)<=12*ppi for q in near for z,_,_ in lines): continue
        e.update(expected_fe='NOT_REQUIRED',neighbor='WALL',exposure='CONCEALED',rule_ids=['FE-05'],exposure_by_neighbor_in={'WALL':round((b-a)/ppi,2)})
        e.setdefault('notes',[]).append('V4.6: narrow clearance to double-line full-height wall; elevation inference.')
        r['v40_resolved']=True
