"""Conservative geometric continuation checks; no project-specific coordinates."""
from .resolve_v40 import _split, _stack_pairs


def reconcile(runs, units, ppi):
    if ppi <= 0: return
    by_id = {u['cabinet_id']: u for u in units}
    for r in runs:
        u = by_id.get(r['cabinet_id'])
        if not u or u.get('kind','CABINET') != 'CABINET' or r['side'] not in ('left','right') or r.get('enclosure') or r.get('depth_conflict'): continue
        side = r['side']; x = r['edge_x']; a,b = r['y0'],r['y1']
        for v in units:
            if v is u or v.get('kind','CABINET') != 'CABINET': continue
            gap = v['x0']-x if side=='right' else x-v['x1']
            if not -.25*ppi <= gap <= .75*ppi: continue
            if v['y0'] > a+.25*ppi or v['y1'] < b-.25*ppi: continue
            if (side=='right' and v['x1']<=x) or (side=='left' and v['x0']>=x): continue
            if any(k in ('EQUIPMENT_REMOVABLE','EQUIPMENT_PERMANENT','DEPTH') for _,_,k,_ in r.get('rows',[])): continue
            e=r['eval']; e.update(expected_fe='NOT_REQUIRED',neighbor='CABINET',exposure='CONCEALED',rule_ids=['FE-06'],continuous_exposure_in=0,exposure_by_neighbor_in={'CABINET':round((b-a)/ppi,3)})
            e['notes'].append('V4.4: adjacent cabinet covers side span; elevation continuation inferred.')
            r['v40_resolved']=True
            break


def share_continuous(runs, units, segments, ppi):
    if ppi<=0: return
    _,vs,_,_ = _split(segments,ppi)
    by_id={u['cabinet_id']:u for u in units}
    for top,low in _stack_pairs(runs,ppi):
        if any(r.get('enclosure') or r.get('depth_conflict') or r.get('ambiguous_fe') for r in (top,low)): continue
        if any(by_id.get(r['cabinet_id'],{}).get('kind','CABINET')!='CABINET' for r in (top,low)): continue
        if any(r['eval']['expected_fe']!='REQUIRED' for r in (top,low)): continue
        if any(r['eval']['neighbor']!='OPEN' for r in (top,low)): continue
        if abs(top['edge_x']-low['edge_x'])>.25*ppi: continue
        # Require one uninterrupted native stroke spanning both side runs, not merely alignment.
        if not any(abs(x-top['edge_x'])<=.25*ppi and a<=top['y0']+.25*ppi and b>=low['y1']-.25*ppi for x,a,b in vs): continue
        tags=top['fe_tags']+low['fe_tags']
        if tags:
            for r in (top,low):
                if not r['fe_tags']:
                    r['fe_tags']=list(tags)
                    r['eval']['notes'].append('V4.4: FE evidence shared along uninterrupted aligned cabinet edge; panel continuity inferred.')
        else:
            # Keep both missing checks: a continuous drawn edge alone cannot prove one physical panel.
            continue
