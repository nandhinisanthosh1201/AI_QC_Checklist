"""Recover open shelf/drawer base enclosures from native rails and a physical plinth.
No FE text or drawing identifiers are used. Existing confirmed side evidence is retained.
"""
from .resolve_v40 import _split, _covers
from .toe_kick import strips
from .stack_v414 import _union


def recover(units,runs,cells,segments,ppi,floor,region):
    hs,vs,_,_=_split(segments,ppi)
    rails=[]
    for x,a,b in sorted(vs):
        hit=next((q for q in rails if abs(q[0]-x)<=.12*ppi),None)
        if hit is None: rails.append([x,[(a,b)]])
        else: hit[1].append((a,b))
    rails=[(x,a,b) for x,sp in rails for a,b in _union(sp,.15*ppi)]
    result=[]
    kick_candidates = strips(segments,floor,ppi,region)
    for u in units:
        if u.get('kind','CABINET')!='CABINET' or u['zone']!='BASE' or u['y1']-u['y0']>20*ppi or floor-u['y1']<9*ppi:continue
        opts=[]
        for kl,kt,kr,kb in kick_candidates:
            if abs(kl-u['x0'])>1.6*ppi or abs(kr-u['x1'])>1.6*ppi:continue
            for l,a,b in rails:
                if not kl-1.2*ppi<=l<=kl+.2*ppi or b<kt-.3*ppi:continue
                for r,c,d in rails:
                    if not kr-1.6*ppi<=r<=kr+.3*ppi or d<kt-.3*ppi:continue
                    t=max(a,c)
                    if not 20*ppi<=kt-t<=35*ppi or t>u['y0']-.8*ppi or kt<u['y1']+2*ppi:continue
                    if not _covers(hs,t,l,r,.45*ppi) or not _covers(hs,kt,l,r,.45*ppi):continue
                    divs={round(y/ppi,1) for x,z,y in hs if t+2*ppi<y<kt-2*ppi and _covers(hs,y,l+.12*(r-l),r-.12*(r-l),.45*ppi)}
                    if len(divs)<2:continue
                    if any(v is not u and min(r,v['x1'])-max(l,v['x0'])>ppi and min(kt,v['y1'])-max(t,v['y0'])>ppi for v in units):continue
                    if any(q.get('door_screen') and l<= (q['x0']+q['x1'])/2<=r and t<= (q['y0']+q['y1'])/2<=kt for q in cells.values()):continue
                    if not (l-.3*ppi <= u["x0"] and u["x1"] <= r+.3*ppi and t <= u["y0"] and u["y1"] <= kt):continue
                    # Prefer the supported outer enclosure, never the expected setback.
                    opts.append((-(r-l)*(kt-t),l,t,r,kt))
        if not opts:continue
        _,l,t,r,b=min(opts); l,t,r,b=map(round,(l,t,r,b))
        old=[u[k] for k in ('x0','y0','x1','y1')]
        ids=[q['id'] for q in cells.values() if l-.2*ppi<=q['x0'] and q['x1']<=r+.2*ppi and t-.2*ppi<=q['y0'] and q['y1']<=b+.2*ppi]
        u.update(x0=l,y0=t,x1=r,y1=b,cells=ids)
        for s in runs:
            if s['cabinet_id']!=u['cabinet_id'] or s['side'] not in ('left','right'):continue
            x=l if s['side']=='left' else r; e=s['eval']; n=e['neighbor']; s.update(edge_x=x,y0=t,y1=b,cells=ids,rows=[(x,y,n,None) for y in range(t,b+1)])
            e.update(exposure_by_neighbor_in={n:round((b-t)/ppi,2)},continuous_exposure_in=round((b-t)/ppi,2) if e['expected_fe']=='REQUIRED' else 0,intervals=[dict(kind=n,y0=t,y1=b,length_in=round((b-t)/ppi,2))])
            e['notes'].append('V4.15 full base enclosure recovered from continuous rails, crossbars and independently closed toe kick; prior side exposure retained.')
        result.append(dict(cabinet_id=u['cabinet_id'],old_bbox=old,compartments=[],bbox_px=[l,t,r,b],recovered_cells=ids))
    return result
