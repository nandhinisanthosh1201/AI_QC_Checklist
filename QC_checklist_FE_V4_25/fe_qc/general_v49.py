"""Evidence-gated recovery for integrated casework and partially exposed ends."""
import re
from .general_v47 import FINISH, ID
from .validation_v21 import eligible, EXCLUDE
from . import config as C


def recover_stacked(cells, segments, ppi):
    if ppi <= 0: return []
    seeds = [c for c in cells.values() if c['kind']=='CABINET']
    recovered=[]
    for c in cells.values():
        if c['kind']!='UNKNOWN' or not eligible(c) or not (12<=c['h_in']<=48 and 10<=c['w_in']<=60): continue
        txt=c.get('text','')
        if EXCLUDE.search(txt) or not (ID.search(txt) and FINISH.search(txt)): continue
        x0,y0,x1,y1=(c[k] for k in ('x0','y0','x1','y1'))
        aligned=any(abs(s['x0']-x0)<=.8*ppi and abs(s['x1']-x1)<=.8*ppi and min(abs(s['y0']-y1),abs(y0-s['y1']))<=1.5*ppi for s in seeds)
        if not aligned: continue
        pulls=any(not d and g<=.65 and abs(a[0]-b[0])<=.2*ppi and 1.5*ppi<=abs(a[1]-b[1])<=14*ppi and x0+.5*ppi< (a[0]+b[0])/2 <x1-.5*ppi and y0+.4*ppi<min(a[1],b[1]) and max(a[1],b[1])<y1-.4*ppi for a,b,d,g,w in segments)
        if pulls:
            c.update(kind='CABINET',reason='V4.9 aligned stacked enclosure with finish, component ID and pull')
            recovered.append(c['id'])
    return recovered


def recover_vanities(units,runs,cells,texts,segments,ppi,floor_y):
    if ppi<=0:return []
    recovered=[]
    for c in cells.values():
        if c['kind'] not in ('UNKNOWN','OPEN') or c.get('door_screen') or c.get('touches_border'):continue
        x0,y0,x1,y1=(c[k] for k in ('x0','y0','x1','y1'))
        w,h=(x1-x0)/ppi,(y1-y0)/ppi
        if not (18<=w<=180 and 12<=h<=30 and 5<=(floor_y-y1)/ppi<=20 and 22<=(floor_y-y0)/ppi<=40):continue
        local=[t.text.upper() for t in texts if x0-3*ppi<=t.cx<=x1+3*ppi and y0-16*ppi<=t.cy<=y1+2*ppi]
        below=[t.text.upper() for t in texts if x0<=t.cx<=x1 and y1<=t.cy<=min(floor_y,y1+10*ppi)]
        if not any('SINK' in t or 'FAUCET' in t for t in local):continue
        if not any('OPEN' in t for t in below) or not any('WALL' in t for t in below):continue
        if not any(FINISH.search(t) for t in local) and not any(re.search(r'\bH-4\.1\.1\b',t) for t in local):continue
        if any(max(0,min(x1,u['x1'])-max(x0,u['x0']))*max(0,min(y1,u['y1'])-max(y0,u['y0']))>.45*(x1-x0)*(y1-y0) for u in units):continue
        cid=f'VAN-{len(units)+1:02d}'
        units.append(dict(cabinet_id=cid,kind='SINK_CASEWORK',zone='MID',x0=x0,y0=y0,x1=x1,y1=y1,cells=[c['id']]))
        for side,x,sign in [('left',x0,-1),('right',x1,1)]:
            wall=any(not d and g<=.55 and abs(a[0]-b[0])<=.15*ppi and 0<sign*((a[0]+b[0])/2-x)<=3*ppi and min(a[1],b[1])<y0-12*ppi and max(a[1],b[1])>y1+5*ppi for a,b,d,g,w in segments)
            neighbor='WALL' if wall else 'OPEN'
            runs.append(dict(cabinet_id=cid,side=side,zone='MID',edge_x=x,y0=y0,y1=y1,cells=[c['id']],rows=[],v40_resolved=True,eval=dict(expected_fe='NOT_REQUIRED' if wall else 'REQUIRED',neighbor=neighbor,exposure='CONCEALED' if wall else 'EXPOSED',rule_ids=['FE-05' if wall else ('FE-01' if side=='left' else 'FE-02')],exposure_by_neighbor_in={neighbor:round(h,2)},notes=['V4.9 enclosed suspended sink face with local sink, bracket/finish and open-below evidence.'])))
        recovered.append(c['id'])
    return recovered


def preserve_partial(runs,units,ppi):
    if ppi<=0:return
    for r in runs:
        e=r['eval']
        if r['side'] not in ('left','right') or r.get('depth_conflict') or r.get('enclosure') or r.get('continuation_boundary'):continue
        if not any('V4.7 partial shared boundary' in n for n in e.get('notes',[])):continue
        a,b=r['y0'],r['y1']; x=r['edge_x']; spans=[]
        for u in units:
            if u['cabinet_id'] in r.get('cabinet_ids',[r['cabinet_id']]) or u.get('kind','CABINET') not in ('CABINET','SINK_CASEWORK'):continue
            gap=u['x0']-x if r['side']=='right' else x-u['x1']
            if -.25*ppi<=gap<=.75*ppi:spans.append((u['y0'],u['y1']))
        exposed=sorted({y for _,y,k,_ in r.get('rows',[]) if a<=y<=b and k=='OPEN' and not any(lo-.25*ppi<=y<=hi+.25*ppi for lo,hi in spans)})
        longest=cur=0;prev=None
        for y in exposed:
            cur=cur+1 if prev is not None and y==prev+1 else 1
            longest=max(longest,cur);prev=y
        if longest/ppi>=C.EXPOSED_MIN_IN:
            e.update(expected_fe='REQUIRED',neighbor='OPEN',exposure='PARTIAL',continuous_exposure_in=round(longest/ppi,3),rule_ids=['FE-09'])
            e['notes'].append('V4.9 independently sampled exposed segment remains after subtracting adjacent component coverage.')
