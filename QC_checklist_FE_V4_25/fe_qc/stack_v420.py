"""Recover independently identified stacked cabinets before FE association.
No FE annotations are used as detection evidence. Restrict to a confirmed
column with distinct component IDs and contiguous closed cabinet cells.
"""
from .general_v47 import ID, FINISH
from .validation_v21 import EXCLUDE
from .sides import zone_of

def _recover(units,runs,cells,ppi,floor):
    if ppi<=0:return []
    groups={}
    for c in cells.values():
        ids=set(ID.findall(c.get('text','')))
        if len(ids)>1 or EXCLUDE.search(c.get('text','')) or c['kind'] not in ('CABINET','UNKNOWN') or c.get('door_screen') or c.get('touches_border'):continue
        if not (10<=c['w_in']<=60 and 12<=c['h_in']<=48):continue
        if not ids and not (c['kind']=='CABINET' and FINISH.search(c.get('text',''))):continue
        groups.setdefault(next(iter(ids)) if ids else ('geometry',c['id']),[]).append(c)
    candidates=[dict(max(v,key=lambda c:(c['x1']-c['x0'])*(c['y1']-c['y0']))) for v in groups.values()]
    for c in candidates:
        for v in cells.values():
            if v['kind']!='CABINET' or v['id']==c['id'] or ID.search(v.get('text','')):continue
            if abs(v['y0']-c['y0'])>.5*ppi or abs(v['y1']-c['y1'])>.5*ppi:continue
            if min(abs(v['x1']-c['x0']),abs(v['x0']-c['x1']))>.5*ppi:continue
            c['x0']=min(c['x0'],v['x0']);c['x1']=max(c['x1'],v['x1'])
    out=[]
    for seed in sorted(candidates,key=lambda c:c['y0']):
        if seed['kind']!='CABINET':continue
        col=sorted([c for c in candidates if abs(c['x0']-seed['x0'])<=1*ppi and abs(c['x1']-seed['x1'])<=1*ppi],key=lambda c:c['y0'])
        if len(col)<3 or sum(c['kind']=='CABINET' for c in col)<2:continue
        if any(not -0.2*ppi<=b['y0']-a['y1']<=2*ppi for a,b in zip(col,col[1:])):continue
        l=min(c['x0'] for c in col); r=max(c['x1'] for c in col); t=col[0]['y0']; b=col[-1]['y1']
        if not 1*ppi<=floor-b<=8*ppi:continue
        old=[u for u in units if u.get('kind','CABINET')=='CABINET' and u['x0']>=l-ppi and u['x1']<=r+ppi and u['y0']>=t-ppi and u['y1']<=b+ppi]
        if len(old)<2:continue
        # Only remove narrow panel candidates lying within the confirmed column envelope or its wall filler.
        panels=[u for u in units if u.get('kind')=='PANEL' and u['x1']-u['x0']<=1.5*ppi and u['y0']>=t-ppi and u['y1']<=b+ppi and (abs(u['x1']-l)<=1.5*ppi or abs(u['x1']-r)<=.8*ppi)]
        ids={u['cabinet_id'] for u in old+panels}
        prior=[q for q in runs if q['cabinet_id'] in ids]
        wall=any(c['kind']=='WALL' and 0<=l-c['x1']<=3*ppi and c['y0']<=t+ppi and c['y1']>=b-ppi for c in cells.values())
        exposed=any(q['side']=='right' and abs(q['edge_x']-r)<=1.5*ppi and q['eval']['neighbor']=='OPEN' and q['eval']['expected_fe']=='REQUIRED' for q in prior)
        if not wall or not exposed:continue
        units[:]=[u for u in units if u['cabinet_id'] not in ids]; runs[:]=[q for q in runs if q['cabinet_id'] not in ids]
        for i,c in enumerate(col):
            cid=f'STK-{c["id"]:03d}'; y0,y1=c['y0'],c['y1']; c['kind']='CABINET'; c['reason']='V4.20 independently identified aligned enclosure'
            zone='BASE' if i==len(col)-1 else 'UPPER' if floor-y0>=60*ppi else 'MID'
            units.append(dict(cabinet_id=cid,kind='CABINET',zone=zone,x0=l,y0=y0,x1=r,y1=y1,cells=[c['id']]))
            for side,x,neighbor,expected,rule in [('left',l,'WALL','NOT_REQUIRED','FE-05'),('right',r,'OPEN','REQUIRED','FE-02')]:
                runs.append(dict(cabinet_id=cid,side=side,zone=zone,edge_x=x,y0=y0,y1=y1,cells=[c['id']],rows=[],v40_resolved=True,eval=dict(expected_fe=expected,neighbor=neighbor,exposure='CONCEALED' if side=='left' else 'EXPOSED',rule_ids=[rule],exposure_by_neighbor_in={neighbor:round((y1-y0)/ppi,2)},notes=['V4.20 distinct component ID and closed aligned enclosure; column-side context inferred.'])))
            out.append(dict(cabinet_id=cid,recovered_cells=[c['id']],component_id=ID.search(c['text']).group() if ID.search(c['text']) else None,bbox_px=[l,y0,r,y1],compartments=[[l,y0,r,y1]]))
        break
    return out


def recover(units,runs,cells,ppi,floor):
    # Evaluate both orientations using the same geometry and evidence rules.
    out=_recover(units,runs,cells,ppi,floor)
    if out:return out
    from copy import deepcopy
    u,r,c=deepcopy((units,runs,cells))
    def flip_box(q):q['x0'],q['x1']=-q['x1'],-q['x0']
    def flip_run(q):
        q['edge_x']=-q['edge_x'];q['side']={'left':'right','right':'left'}.get(q['side'],q['side'])
        q['rows']=[(-x,y,k,i) for x,y,k,i in q.get('rows',[])]
    for q in u:flip_box(q)
    for q in c.values():flip_box(q)
    for q in r:flip_run(q)
    out=_recover(u,r,c,ppi,floor)
    if not out:return []
    for q in u:flip_box(q)
    for q in r:
        flip_run(q)
        if q.get('cabinet_id','').startswith('STK-') and q['eval']['neighbor']=='OPEN':q['eval']['rule_ids']=['FE-01' if q['side']=='left' else 'FE-02']
    for q in out:
        for b in [q['bbox_px']]+q['compartments']:b[0],b[2]=-b[2],-b[0]
    for q in out:
        for i in q['recovered_cells']:cells[i]['kind']=c[i]['kind'];cells[i]['reason']=c[i]['reason']
    units[:]=u;runs[:]=r
    return out
