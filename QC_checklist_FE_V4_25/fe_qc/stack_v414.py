"""Recover a tall cabinet assembly from native enclosure rails and independently
confirmed cabinet cells. FE text is never used for recovery or exposure.
"""
from .resolve_v40 import _split, _covers
from . import config as C


def _union(spans, tol):
    out=[]
    for a,b in sorted(spans):
        if out and a<=out[-1][1]+tol: out[-1]=(out[-1][0],max(b,out[-1][1]))
        else: out.append((a,b))
    return out


def recover(units,runs,cells,segments,ppi,floor):
    if ppi<=0:return []
    hs,vs,_,_= _split(segments,ppi)
    tol=.12*ppi
    rails=[]
    for x,a,b in sorted(vs):
        hit=next((q for q in rails if abs(q[0]-x)<=tol),None)
        if hit is None: rails.append([x,[(a,b)]])
        else: hit[1].append((a,b))
    rails=[(x,a,b) for x,sp in rails for a,b in _union(sp,.20*ppi) if b-a>=55*ppi]
    seeds=[c for c in cells.values() if c['kind']=='CABINET' and not c.get('door_screen')]
    options=[]
    for l,a,b in rails:
        for r,c,d in rails:
            w=r-l; top=max(a,c); bot=min(b,d)
            if not 12*ppi<=w<=48*ppi or not 55*ppi<=bot-top<=100*ppi or not 2*ppi<=floor-bot<=8*ppi:continue
            # A paired enclosure must have full top/bottom crossbars. Recover
            # the highest door band, not a decorative soffit above it.
            ys=sorted({round(y,2) for x,z,y in hs if top-.2*ppi<=y<=bot+.2*ppi and z-x>=.5*w and _covers(hs,y,l,r,.8*ppi)})
            if not ys or abs(ys[-1]-bot)>.3*ppi:continue
            inside=[s for s in seeds if l-.3*ppi<=s['x0'] and s['x1']<=r+.3*ppi and top<=s['y0'] and s['y1']<=bot+.3*ppi]
            if len(inside)<2 or max(s['y1'] for s in inside)<bot-ppi or min(s['y0'] for s in inside)>bot-25*ppi:continue
            # Recovery is needed only if an independently confirmed seed is
            # missing from the upper part of the enclosure.
            earliest=min(s['y0'] for s in inside)
            if earliest-top<12*ppi:continue
            diagonals=[]
            for p,q,da,g,_ in segments:
                dx=q[0]-p[0];dy=q[1]-p[1]
                if g>.65 or min(abs(dx),abs(dy))<2*ppi:continue
                if l-.2*ppi<=min(p[0],q[0]) and max(p[0],q[0])<=r+.2*ppi and top-.2*ppi<=min(p[1],q[1]) and max(p[1],q[1])<earliest:
                    diagonals.append((min(p[1],q[1]),max(p[1],q[1]),dx*dy))
            if len(diagonals)<4 or not any(k>0 for _,_,k in diagonals) or not any(k<0 for _,_,k in diagonals):continue
            first=min(x for x,_,_ in diagonals)
            top_candidates=[y for y in ys if abs(y-first)<=.5*ppi]
            if not top_candidates:continue
            top=min(top_candidates,key=lambda y:abs(y-first))
            if earliest-top<12*ppi:continue
            # Exclude explicit door candidates, and avoid spanning more than
            # one existing cabinet column or swallowing a neighboring unit.
            if any(s.get('door_screen') and l<= (s['x0']+s['x1'])/2<=r and top<= (s['y0']+s['y1'])/2<=bot for s in cells.values()):continue
            members=[u for u in units if u.get('kind','CABINET')=='CABINET' and l-.8*ppi<=u['x0'] and u['x1']<=r+.8*ppi and top-.8*ppi<=u['y0'] and u['y1']<=bot+.8*ppi]
            if len(members)<2:continue
            if any(u not in members and max(0,min(r,u['x1'])-max(l,u['x0']))*max(0,min(bot,u['y1'])-max(top,u['y0']))>.12*(u['x1']-u['x0'])*(u['y1']-u['y0']) for u in units):continue
            options.append((w*(bot-top),l,top,r,bot,members,inside,ys))
    recovered=[]
    for _,l,t,r,b,members,seeds_in,ys in sorted(options,key=lambda q:q[0],reverse=True):
        if any(u not in units for u in members):continue
        ids={u['cabinet_id'] for u in members}
        prior=[s for s in runs if s['cabinet_id'] in ids]
        # Retain the physical component boundaries as audit evidence, while
        # validating the outer finished end as a single tall assembly.
        box=tuple(round(v) for v in (l,t,r,b)); l,t,r,b=box
        cuts=[t]
        for y in ys:
            if t+6*ppi<y<b-6*ppi and y-cuts[-1]>=6*ppi: cuts.append(round(y))
        cuts.append(b)
        cid=next(u['cabinet_id'] for u in members)
        covered_ids=[c['id'] for c in cells.values() if l-.3*ppi<=c['x0'] and c['x1']<=r+.3*ppi and t-.3*ppi<=c['y0'] and c['y1']<=b+.3*ppi]
        unit=dict(cabinet_id=cid,kind='CABINET',zone='TALL',x0=l,y0=t,x1=r,y1=b,cells=covered_ids,stack_compartments=[[l,a,r,z] for a,z in zip(cuts,cuts[1:])])
        for u in members:units.remove(u)
        runs[:]=[s for s in runs if s['cabinet_id'] not in ids]
        units.append(unit)
        # Intersect outer side with actual adjacent confirmed components.
        # For each uncovered interval require prior positive exposure from a
        # component on this same side, not the existence of an FE annotation.
        for side,x in [('left',l),('right',r)]:
            spans=[]
            for u in units:
                if u is unit or u.get('kind','CABINET') not in ('CABINET','SINK_CASEWORK'):continue
                gap=(u['x0']-x) if side=='right' else (x-u['x1'])
                if -.5*ppi<=gap<=.9*ppi and min(b,u['y1'])>max(t,u['y0']):spans.append((max(t,u['y0']),min(b,u['y1'])))
            closed=_union(spans,.35*ppi)
            cursor=t; parts=[]
            for lo,hi in closed:
                if lo>cursor+.25*ppi:parts.append((cursor,lo))
                cursor=max(cursor,hi)
            if b>cursor+.25*ppi:parts.append((cursor,b))
            if not parts:parts=[(t,b)]
            for lo,hi in parts:
                concealed=(len(closed)==1 and closed[0][0]<=t+.25*ppi and closed[0][1]>=b-.25*ppi)
                support=[s for s in prior if s['side']==side and abs(s['edge_x']-x)<=1.3*ppi and s['eval']['expected_fe']=='REQUIRED' and min(hi,s['y1'])-max(lo,s['y0'])>=min(3*ppi,.5*(hi-lo))]
                # Fully exposed outer edge can be inferred from the same
                # continuous rail and a supported part of that edge.
                required=bool(support) and not concealed and hi-lo>=C.EXPOSED_MIN_IN*ppi
                neighbor='CABINET' if concealed else 'OPEN' if required else 'UNKNOWN'
                expected='NOT_REQUIRED' if concealed else 'REQUIRED' if required else 'VERIFY'
                lo,hi=round(lo),round(hi)
                runs.append(dict(cabinet_id=cid,side=side,zone='TALL',edge_x=x,y0=lo,y1=hi,cells=covered_ids,rows=[(x,y,neighbor,None) for y in range(lo,hi+1)],v40_resolved=True,eval=dict(expected_fe=expected,neighbor=neighbor,exposure='CONCEALED' if concealed else 'EXPOSED' if required else 'VERIFY',rule_ids=['FE-06' if concealed else 'FE-01' if required and side=='left' else 'FE-02' if required else 'FE-09'],exposure_by_neighbor_in={neighbor:round((hi-lo)/ppi,2)},continuous_exposure_in=round((hi-lo)/ppi,2) if required else 0,notes=['V4.14 continuous native outer rail, crossbars, confirmed cabinet seeds and independent upper swing evidence; shared finished-end continuity inferred from elevation.'])))
        recovered.append(dict(cabinet_id=cid,bbox_px=box,compartments=unit['stack_compartments'],replaced_ids=sorted(ids),recovered_cells=covered_ids))
    return recovered
