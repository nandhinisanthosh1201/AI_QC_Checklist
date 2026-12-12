"""Bounded horizontal recovery of independently marked, aligned door faces."""
from .validation_v21 import validate as baseline, eligible, EXCLUDE

def recover(cells, ppi):
    seeds = [c for c in cells.values() if c.get('validated_seed') and c['kind']=='CABINET']
    frontier=seeds
    recovered=[]
    # Two hops cover a neighbouring double-door box; no unlimited propagation.
    for hop in (1,2):
        batch=[]
        for c in cells.values():
            if c['kind']!='UNKNOWN' or c.get('original_kind')!='CABINET' or not eligible(c): continue
            if EXCLUDE.search(c.get('text','')): continue
            w=c['x1']-c['x0']; h=c['y1']-c['y0']
            if not (8<=c['w_in']<=36 and 14<=c['h_in']<=84): continue
            if min(c.get('diag_pos',0),c.get('diag_neg',0)) < .30*w or c.get('diag_len',0)<.9*w: continue
            for s in frontier:
                sw=s['x1']-s['x0']; sh=s['y1']-s['y0']
                gap=max(c['x0']-s['x1'],s['x0']-c['x1'])
                if not 0<=gap<=max(3,1.0*ppi): continue
                if abs(c['y0']-s['y0'])>max(3,.5*ppi) or abs(c['y1']-s['y1'])>max(3,.5*ppi): continue
                if not .8<=w/max(1,sw)<=1.25 or not .95<=h/max(1,sh)<=1.05: continue
                batch.append((c,s)); break
        frontier=[]
        for c,s in batch:
            c.update(kind='CABINET',reason='V2.3 aligned enclosure + opposing diagonal evidence + bounded seed recovery',assembly_seed_ids=s.get('assembly_seed_ids',[s['id']]),recovery_hop=hop)
            frontier.append(c); recovered.append(c['id'])
        if not frontier: break
    return recovered

def validate(cells, vector=False, ppi=3.4):
    rejected=baseline(cells,vector,ppi)
    if vector: recover(cells,ppi)
    return [i for i in rejected if cells[i]['kind']!='CABINET']

def reconcile_internal_sampling(runs, units, ppi):
    """Repair tiny UNKNOWN edge sampling gaps only at mutually confirmed same-tier joints.

    Depth is not established by this operation; existing depth checks still apply.
    """
    by_id={u['cabinet_id']:u for u in units}
    for r in runs:
        if r['side'] not in ('left','right'): continue
        u=by_id.get(r['cabinet_id'])
        if not u: continue
        unknown=[v for v in r['rows'] if v[2]=='UNKNOWN']
        if not unknown or len(unknown)>max(1,.5*ppi): continue
        if any(v[2] not in ('CABINET','UNKNOWN') for v in r['rows']): continue
        for q in runs:
            if q['side']==r['side'] or q['side'] not in ('left','right') or q['cabinet_id']==r['cabinet_id'] or q['zone']!=r['zone']: continue
            if abs(q['edge_x']-r['edge_x'])>max(2,.25*ppi): continue
            if abs(q['y0']-r['y0'])>max(2,.5*ppi) or abs(q['y1']-r['y1'])>max(2,.5*ppi): continue
            if not q['rows'] or any(v[2]!='CABINET' for v in q['rows']): continue
            other=by_id.get(q['cabinet_id'])
            if not other: continue
            own=set(u['cells']); adjacent=set(other['cells'])
            if not all(v[3] in adjacent for v in r['rows'] if v[2]=='CABINET'): continue
            if not all(v[3] in own for v in q['rows']): continue
            target=next(iter(adjacent))
            r['rows']=[(x,y,'CABINET',target) if k=='UNKNOWN' else (x,y,k,n) for x,y,k,n in r['rows']]
            r['sampling_gap_repaired']=len(unknown)
            break
