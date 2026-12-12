"""Recover dimension-bounded cabinet rows using native enclosure and swing evidence."""
from .resolve_v40 import _split, _covers
from .stack_v414 import _union
from .validation_v21 import EXCLUDE

def conceal(run, why, ppi):
    e=run['eval']; e.update(neighbor='CABINET',expected_fe='NOT_REQUIRED',exposure='CONCEALED',rule_ids=['FE-06'],continuous_exposure_in=0)
    e.update(exposure_by_neighbor_in={'CABINET': round((run['y1']-run['y0'])/ppi,2)}, intervals=[dict(kind='CABINET',y0=run['y0'],y1=run['y1'],length_in=round((run['y1']-run['y0'])/ppi,2))])
    e['notes'].append(why)

def reconcile_panels(units,runs,ppi):
    out=[]
    for u in units:
        if u.get('kind')!='PANEL' or u['x1']-u['x0']>1.6*ppi:continue
        for q in runs:
            if q['cabinet_id']!=u['cabinet_id'] or q['side'] not in ('left','right') or q['eval']['expected_fe']!='REQUIRED':continue
            x=q['edge_x']; t,b=q['y0'],q['y1']; spans=[]
            for c in units:
                if c.get('kind','CABINET')!='CABINET':continue
                gap=c['x0']-x if q['side']=='right' else x-c['x1']
                if -.35*ppi<=gap<=.65*ppi:spans.append((max(t,c['y0']),min(b,c['y1'])))
            cover=sum(z-a for a,z in _union([(a,z) for a,z in spans if z>a],.9*ppi))
            if cover>=.85*(b-t):
                conceal(q,'V4.22 narrow panel inner face covered by confirmed adjacent cabinet enclosure',ppi);out.append({'panel_id':u['cabinet_id'],'side':q['side']})
    return out

def recover(units,runs,cells,segments,ppi,floor,bounds):
    hs,vs,_,_= _split(segments,ppi)
    seeds=[u for u in units if u.get('kind','CABINET')=='CABINET' and u['zone']=='BASE' and 18*ppi<=u['y1']-u['y0']<=35*ppi]
    changes=[]
    for seed in seeds:
        t,b=seed['y0'],seed['y1']
        # Only use a full-height floor-adjacent reference cabinet.
        if not 27*ppi<=b-t<=35*ppi or not -.5*ppi<=floor-b<=8*ppi:continue
        def vertical(x):
            pieces=_union([(max(t,a),min(b,z)) for xx,a,z in vs if abs(xx-x)<=.65*ppi and z>t and a<b],.4*ppi)
            return sum(z-a for a,z in pieces)>=.85*(b-t)
        xs=sorted(set(bounds))
        for l,r in sorted(((l,r) for i,l in enumerate(xs) for r in xs[i+1:] if 10*ppi<=r-l<=36*ppi), key=lambda q:(-q[1],-sum(1 for c in cells.values() if c['kind']=='UNKNOWN' and q[0]-.4*ppi<=c['x0'] and c['x1']<=q[1]+.4*ppi and t-.4*ppi<=c['y0'] and c['y1']<=b+.4*ppi),-q[0])):
            if not 10*ppi<=r-l<=36*ppi or not (r<=seed['x0']+.5*ppi or l>=seed['x1']-.5*ppi):continue
            if min(abs(r-seed['x0']),abs(l-seed['x1']))>40*ppi:continue
            if not (vertical(l) and vertical(r) and _covers(hs,t,l,r,.65*ppi) and (_covers(hs,b,l,r,.65*ppi) or (abs(floor-b)<=ppi and _covers(hs,floor,l,r,.35*ppi)))):continue
            if any(c.get('door_screen') and l<(c['x0']+c['x1'])/2<r and t<(c['y0']+c['y1'])/2<b for c in cells.values()):continue
            overlaps=[u for u in units if min(r,u['x1'])-max(l,u['x0'])>ppi and min(b,u['y1'])-max(t,u['y0'])>ppi]
            if len(overlaps)>1 or any(u.get('kind','CABINET')!='CABINET' or abs(u['x0']-l)>.8*ppi or abs(u['x1']-r)>.8*ppi or abs(u['y1']-b)>.8*ppi for u in overlaps):continue
            # Require opposite long diagonals inside the candidate, or an existing cabinet seed.
            slopes=set()
            for a,z,d,g,w in segments:
                dx=z[0]-a[0];dy=z[1]-a[1]
                if abs(dx)<.7*ppi or abs(dy)<2*ppi or abs(dx/dy)>4:continue
                if l-.3*ppi<=min(a[0],z[0]) and max(a[0],z[0])<=r+.3*ppi and t-.3*ppi<=min(a[1],z[1]) and max(a[1],z[1])<=b+.3*ppi:slopes.add(dx*dy>0)
            if not overlaps and len(slopes)<2:continue
            ids=[c['id'] for c in cells.values() if l-.4*ppi<=c['x0'] and c['x1']<=r+.4*ppi and t-.4*ppi<=c['y0'] and c['y1']<=b+.4*ppi]
            if not overlaps and not any(cells[i]['kind'] in ('UNKNOWN','CABINET') and cells[i]['y1']-cells[i]['y0']>=.75*(b-t) for i in ids):continue
            if overlaps:
                u=overlaps[0];old=[u[k] for k in ('x0','y0','x1','y1')]
                if abs(u['y0']-t)<ppi:continue
                u.update(x0=l,x1=r,y0=t,y1=b,cells=ids)
                for q in runs:
                    if q['cabinet_id']==u['cabinet_id'] and q['side'] in ('left','right'):q.update(y0=t,y1=b,cells=ids,edge_x=l if q['side']=='left' else r)
            else:
                old=[l,t,r,b];cid=f'ROW-{len(units)+1:02d}';u=dict(cabinet_id=cid,kind='CABINET',zone='BASE',x0=l,x1=r,y0=t,y1=b,cells=ids);units.append(u)
                for side,x in [('left',l),('right',r)]:
                    wall=any(c['kind']=='WALL' and 0<=(l-c['x1'] if side=='left' else c['x0']-r)<=3*ppi and c['y0']<=t+ppi and c['y1']>=b-ppi for c in cells.values())
                    n='WALL' if wall else 'UNKNOWN';runs.append(dict(cabinet_id=cid,side=side,zone='BASE',edge_x=x,y0=t,y1=b,cells=ids,rows=[],eval=dict(neighbor=n,expected_fe='NOT_REQUIRED' if wall else 'VERIFY',exposure='CONCEALED' if wall else 'UNKNOWN',rule_ids=['FE-05'] if wall else [],exposure_by_neighbor_in={n:round((b-t)/ppi,2)},notes=['V4.22 dimension-bounded enclosure with opposing swing evidence'])))
            changes.append(dict(cabinet_id=u['cabinet_id'],old_bbox=old,bbox_px=[l,t,r,b],recovered_cells=ids,compartments=[]))
    # Reconcile fully covered neighboring ends only when recovery actually changed a row.
    if changes:
        changed={c['cabinet_id'] for c in changes}
        for q in runs:
            if q['side'] not in ('left','right'):continue
            for u in units:
                if u.get('kind','CABINET')!='CABINET' or u['cabinet_id']==q['cabinet_id'] or not (u['cabinet_id'] in changed or q['cabinet_id'] in changed):continue
                edge=u['x1'] if q['side']=='left' else u['x0']
                if abs(edge-q['edge_x'])<=.5*ppi and u['y0']<=q['y0']+.5*ppi and u['y1']>=q['y1']-.5*ppi:conceal(q,'V4.22 complete adjacent cabinet enclosure',ppi);break
    return changes
