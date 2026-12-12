"""Local end evidence and expectation-independent FE association."""
from .fe_detect import is_fe_text
from . import config as C

def assess(run,cells,ppi,region):
    e=run['eval']; rows=run['rows']; span=max(1,run['y1']-run['y0']+1)
    reasons=[]
    if len({r[1] for r in rows})/span<.8: reasons.append('insufficient sampled edge coverage')
    if e['expected_fe']!='REQUIRED' and any(k=='UNKNOWN' for _,_,k,_ in rows): reasons.append('unresolved adjacent region')
    # crop boundary is not evidence of physical open space
    if min(run['edge_x']-region[0],region[2]-run['edge_x'])<C.NEIGHBOR_REACH_IN*ppi: reasons.append('end near crop boundary')
    if e['neighbor']=='DEPTH': reasons.append('depth inferred from elevation only')
    if reasons:
        e.update(expected_fe='VERIFY',exposure='VERIFY'); e['notes'].extend(reasons)

def assign(texts,runs,ppi):
    reach=C.FE_SEARCH_IN*ppi; unassigned=[]
    for r in runs: r['fe_tags']=[]; r['ambiguous_fe']=False
    for t in texts:
        if not is_fe_text(t.text): continue
        candidates=[]
        for i,r in enumerate(runs):
            if r['side']=='bottom': continue
            if not r['y0']-.5*ppi<=t.cy<=r['y1']+.5*ppi: continue
            x=r['edge_x']
            # Enclosure faces are distinct even across a thin panel. A tag on
            # the opposite face cannot be assigned by proximity alone.
            if r.get('enclosure') and ((r['side']=='left' and t.cx>x) or (r['side']=='right' and t.cx<x)): continue
            d=max(t.x0-x,x-t.x1,0)
            if d<=reach:
                outside = t.cx <= x if r['side']=='left' else t.cx >= x
                candidates.append((d + (0 if outside else .75*ppi),i))
        candidates.sort()
        if not candidates: unassigned.append(t); continue
        if len(candidates)>1 and candidates[1][0]-candidates[0][0]<.75*ppi:
            for d,i in candidates:
                if d-candidates[0][0]<.75*ppi: runs[i]['ambiguous_fe']=True
            unassigned.append(t); continue
        runs[candidates[0][1]]['fe_tags'].append(t)
    return unassigned
