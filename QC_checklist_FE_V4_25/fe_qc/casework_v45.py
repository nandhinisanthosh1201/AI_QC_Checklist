"""Conservative suspended sink panel recovery, independent of FE annotations."""
import re

def detect(texts, segments, ppi):
    if not segments or ppi <= 0: return []
    hs=[]; vs=[]
    for a,b,d,g,w in segments:
        if d or g>.35: continue
        if abs(a[1]-b[1])<.15*ppi: hs.append((min(a[0],b[0]),max(a[0],b[0]),(a[1]+b[1])/2))
        if abs(a[0]-b[0])<.15*ppi: vs.append(((a[0]+b[0])/2,min(a[1],b[1]),max(a[1],b[1])))
    out=[]
    for o in texts:
        if not re.search(r'\bOPEN\b',o.text,re.I): continue
        if not any(re.search(r'\bTO WALL\b',t.text,re.I) and abs(t.cx-o.cx)<8*ppi and abs(t.cy-o.cy)<5*ppi for t in texts): continue
        candidates=[]
        for x0,x1,y1 in hs:
            if not (x0<=o.cx<=x1 and 0<=o.cy-y1<=8*ppi and 18*ppi<=x1-x0<=180*ppi): continue
            for a,b,y0 in hs:
                if not (12*ppi<=y1-y0<=30*ppi and abs(a-x0)<.5*ppi and abs(b-x1)<.5*ppi): continue
                if not all(any(abs(x-e)<.5*ppi and lo<=y0+.5*ppi and hi>=y1-.5*ppi for x,lo,hi in vs) for e in (x0,x1)): continue
                nearby=[t.text.upper() for t in texts if x0-40*ppi<=t.cx<=x1+40*ppi and y0-55*ppi<=t.cy<=y1+10*ppi]
                if not any('SINK' in t or 'FAUCET' in t for t in nearby): continue
                if not any(re.search(r'\b(?:PL|WV|LM|WD)-[A-Z0-9]+\b',t) for t in nearby): continue
                candidates.append((abs((y1-y0)/ppi-19.2),x0,y0,x1,y1))
        if not candidates: continue
        _,x0,y0,x1,y1=min(candidates)
        if any(abs(x0-q['bbox'][0])<ppi and abs(y1-q['bbox'][3])<ppi for q in out): continue
        sides={}
        for side,e,sign in [('left',x0,-1),('right',x1,1)]:
            # A full-height wall must extend well above AND below the panel.
            wall=any(0.05*ppi<sign*(x-e)<=3*ppi and lo<y0-12*ppi and hi>y1+5*ppi for x,lo,hi in vs)
            sides[side]='NOT_REQUIRED' if wall else 'REQUIRED'
        out.append(dict(bbox=[round(v) for v in (x0,y0,x1,y1)],sides=sides))
    return out

def integrate(units,runs,texts,segments,ppi):
    for c in detect(texts,segments,ppi):
        x0,y0,x1,y1=c['bbox']
        if any(max(0,min(x1,u['x1'])-max(x0,u['x0']))*max(0,min(y1,u['y1'])-max(y0,u['y0']))>.5*(x1-x0)*(y1-y0) for u in units): continue
        cid=f'VAN-{len(units)+1:02d}'
        units.append(dict(cabinet_id=cid,kind='SINK_CASEWORK',zone='MID',x0=x0,y0=y0,x1=x1,y1=y1,cells=[]))
        for side,expected in c['sides'].items():
            x=x0 if side=='left' else x1; wall=expected=='NOT_REQUIRED'; neighbor='WALL' if wall else 'OPEN'
            runs.append(dict(cabinet_id=cid,side=side,zone='MID',edge_x=x,y0=y0,y1=y1,cells=[],rows=[],v40_resolved=True,eval=dict(expected_fe=expected,neighbor=neighbor,exposure='CONCEALED' if wall else 'EXPOSED',rule_ids=['FE-05' if wall else 'FE-01'],exposure_by_neighbor_in={neighbor:round((y1-y0)/ppi,2)},notes=['V4.5 suspended sink panel; exposure inferred from elevation linework.'])))
