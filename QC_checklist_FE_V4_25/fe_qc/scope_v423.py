"""Recover enclosed mixed rows and reject gray-only reference cabinet evidence."""
from .row_v422 import conceal
from .resolve_v40 import _split, _covers
from .stack_v414 import _union
import math,re

def reference_cells(cells, segments, ppi):
    removed=[]
    for c in cells.values():
        if c['kind']!='CABINET': continue
        l,t,r,b=[c[k] for k in ('x0','y0','x1','y1')]; dark=gray=0
        for a,z,d,g,w in segments:
            x,y=(a[0]+z[0])/2,(a[1]+z[1])/2
            dx,dy=abs(a[0]-z[0]),abs(a[1]-z[1])
            if l+.15*ppi<x<r-.15*ppi and t+.15*ppi<y<b-.15*ppi and min(dx,dy)>.1*ppi:
                if g>=.5: gray+=math.hypot(dx,dy)
                elif g<=.25: dark+=math.hypot(dx,dy)
        if gray>=.6*(b-t) and dark<.15*gray and not re.search(r'\b(?:ADJ|FIXED|PL-[A-Z])\b',c.get('text',''),re.I):
            c.update(kind='REFERENCE',reason='V4.23 pale reference swing geometry without active component evidence');removed.append(c['id'])
    return removed

def recover_mixed(units,runs,cells,segments,texts,ppi,floor):
    hs,vs,_,_=_split(segments,ppi); changes=[]
    # Paired sink enclosures: require an existing vanity, matching physical profile and local sink callout.
    van=[u for u in units if u.get('kind')=='SINK_CASEWORK']
    def add(l,t,r,b,kind,ids):
        cid=f'MIX-{len(units)+1:02d}';u=dict(cabinet_id=cid,kind=kind,zone='BASE' if kind=='CABINET' else 'MID',x0=l,y0=t,x1=r,y1=b,cells=ids);units.append(u)
        for side,x in [('left',l),('right',r)]:
            runs.append(dict(cabinet_id=cid,side=side,zone=u['zone'],edge_x=x,y0=t,y1=b,cells=ids,rows=[],eval=dict(neighbor='UNKNOWN',expected_fe='VERIFY',exposure='VERIFY',rule_ids=[],exposure_by_neighbor_in={},notes=['V4.23 recovered physical enclosure'])))
        return u
    for s in van:
        for c in cells.values():
            l,t,r,b=[c[k] for k in ('x0','y0','x1','y1')]
            if c['kind']!='UNKNOWN' or abs((r-l)-(s['x1']-s['x0']))>1*ppi or abs(b-s['y1'])>.6*ppi or not 12*ppi<=b-t<=30*ppi or abs(l-s['x0'])<ppi:continue
            if not re.search(r'SINK|FAUCET',c.get('text',''),re.I):continue
            if not any(q['kind']=='OPEN' and 'OPEN TO WALL' in q.get('text','').upper() and abs(q['x0']-l)<ppi and abs(q['y0']-b)<ppi for q in cells.values()):continue
            if any(min(r,u['x1'])-max(l,u['x0'])>ppi and min(b,u['y1'])-max(t,u['y0'])>ppi for u in units):continue
            u=add(l,s['y0'],r,s['y1'],'SINK_CASEWORK',[c['id']]);changes.append(u)
    # Recover cabinet rows between two confirmed suspended sink units.
    van=sorted([u for u in units if u.get('kind')=='SINK_CASEWORK'],key=lambda u:u['x0'])
    for a,z in zip(van,van[1:]):
        seeds=[u for u in units if u.get('kind','CABINET')=='CABINET' and a['x1']-ppi<=u['x0']<z['x0'] and 1*ppi<=floor-u['y1']<=8*ppi and 20*ppi<=u['y1']-u['y0']<=35*ppi]
        if not seeds:continue
        s=max(seeds,key=lambda u:u['y1']-u['y0']);t,b=s['y0'],s['y1']
        for c in cells.values():
            l,ct,r,cb=[c[k] for k in ('x0','y0','x1','y1')]
            if c['kind']!='OPEN' or c.get('text','').strip().upper()!='OPEN' or not 8*ppi<=r-l<=30*ppi or abs(ct-t)>ppi or cb<b-ppi or l<a['x1']-ppi or r>z['x0']+ppi:continue
            if not (_covers(hs,b,l,r,.75*ppi) or (abs(cb-floor)<.5*ppi and _covers(hs,floor,l,r,.75*ppi))):continue
            if not any(abs(u['x0']-r)<=ppi or abs(u['x1']-l)<=ppi for u in seeds):continue
            if any(min(r,u['x1'])-max(l,u['x0'])>ppi for u in seeds):continue
            changes.append(add(l,t,r,b if _covers(hs,b,l,r,.75*ppi) else cb,'CABINET',[c['id']]))
        for u in units:
            if u.get('kind','CABINET')!='CABINET' or not a['x1']-ppi<=u['x0']<z['x0'] or abs(u['y0']-t)>ppi or u['y1']>=b-.5*ppi:continue
            if not (_covers(hs,b,u['x0'],u['x1'],.75*ppi) or any(c['kind']=='UNKNOWN' and abs(c['x0']-u['x0'])<ppi and abs(c['x1']-u['x1'])<ppi and abs(c['y1']-b)<ppi and abs(c['y0']-u['y1'])<2*ppi for c in cells.values())):continue
            u['y1']=b
            for q in runs:
                if q['cabinet_id']==u['cabinet_id']:q['y1']=b
            changes.append(u)
    if not changes:return []
    # Re-evaluate shared faces using full-height coverage. Partial outer exposure remains required.
    for q in runs:
        u=next((u for u in units if u['cabinet_id']==q['cabinet_id']),None)
        if not u or q['side'] not in ('left','right'):continue
        t,b=q['y0'],q['y1'];x=q['edge_x'];spans=[]
        for v in units:
            if v is u:continue
            gap=v['x0']-x if q['side']=='right' else x-v['x1']
            if -.3*ppi<=gap<=1.5*ppi and min(b,v['y1'])>max(t,v['y0']):spans.append((max(t,v['y0']),min(b,v['y1'])))
        cover=_union(spans,.5*ppi); length=sum(hi-lo for lo,hi in cover)
        if length>=b-t-.75*ppi:conceal(q,'V4.23 shared physical enclosure',ppi)
        elif cover and u.get('kind','CABINET')=='CABINET' and any(v is not u and v.get('kind','CABINET')=='CABINET' and abs((v['x0'] if q['side']=='right' else v['x1'])-x)<=1.5*ppi and abs(v['y0']-t)<=ppi and 0<=floor-v['y1']<=8*ppi and abs(b-floor)<=.5*ppi and _covers(hs,floor,min(x,v['x0']),max(x,v['x1']),.75*ppi) for v in units):
            conceal(q,'V4.23 adjacent floor-mounted cabinet and continuous plinth boundary',ppi)
        elif cover and u.get('kind','CABINET')=='CABINET' and b-max(hi for lo,hi in cover)>=4*ppi:
            q['eval'].update(neighbor='OPEN',expected_fe='REQUIRED',exposure='PARTIAL',rule_ids=['FE-09'],continuous_exposure_in=(b-max(hi for lo,hi in cover))/ppi);q['eval']['notes'].append('V4.23 exposed lower end below adjacent suspended casework')
        elif u.get('kind')=='SINK_CASEWORK' and not cover:
            wall=any(c['kind']=='WALL' and 0<= (c['x0']-x if q['side']=='right' else x-c['x1'])<=3*ppi and c['y0']<=t and c['y1']>=b for c in cells.values())
            if wall:q['eval'].update(neighbor='WALL',expected_fe='NOT_REQUIRED',exposure='CONCEALED',rule_ids=['FE-05'])
    return [dict(cabinet_id=u['cabinet_id'],bbox_px=[u[k] for k in ('x0','y0','x1','y1')],compartments=[],recovered_cells=u['cells']) for u in changes]
