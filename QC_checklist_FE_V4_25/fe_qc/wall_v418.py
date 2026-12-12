"""Resolve cabinet ends concealed by continuous narrow filler and wall cells."""
def reconcile(runs, cells, ppi):
    changes=[]
    if ppi<=0: return changes
    for r in runs:
        e=r['eval']; side=r['side']
        if side not in ('left','right') or e['neighbor'] not in ('OPEN','UNKNOWN','WALL_CANDIDATE') or r.get('depth_conflict'): continue
        x,a,b=r['edge_x'],r['y0'],r['y1']; h=b-a
        if h<=0: continue
        d=-1 if side=='left' else 1
        candidates=[]
        for c in cells.values():
            if c['kind'] not in ('WALL','PANEL'): continue
            overlap=max(0,min(b,c['y1'])-max(a,c['y0']))
            if overlap<.97*h: continue
            near,far=sorted((d*(c['x0']-x),d*(c['x1']-x)))
            if near<-.3*ppi or far<=0 or near>10*ppi: continue
            if c['kind']=='PANEL' and far-near>6*ppi: continue
            candidates.append((near,far,c))
        end=0; gaps=0; chain=[]
        for near,far,c in sorted(candidates,key=lambda q:q[0]):
            if far<=end: continue
            gap=max(0,near-end)
            if gap>1.5*ppi or gaps+gap>=3*ppi: break
            gaps+=gap; end=far; chain.append(c['id'])
            if c['kind']!='WALL': continue
            e.update(neighbor='WALL',expected_fe='NOT_REQUIRED',exposure='CONCEALED',rule_ids=['FE-05'],exposure_by_neighbor_in={'WALL':round(h/ppi,3)},intervals=[{'kind':'WALL','y0':a,'y1':b,'length_in':round(h/ppi,3)}],coverage=1.0,continuous_exposure_in=0)
            e.setdefault('notes',[]).append('V4.18: full-height wall reached through contiguous narrow filler/panel geometry; uncovered clearance below 3 inches.')
            changes.append({'cabinet_id':r['cabinet_id'],'side':side,'wall_chain_cells':chain,'uncovered_gap_in':round(gaps/ppi,3)})
            break
    return changes
