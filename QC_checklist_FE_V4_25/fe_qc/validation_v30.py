"""Conservative assembly recovery and side-corridor evidence, independent of FE tags."""
import numpy as np
import re
from .validation_v21 import eligible
from .validation_v26 import pulls

def recover(cells, segments, ppi, floor):
    recovered=set()
    candidates=[c for c in cells.values() if c['kind']=='UNKNOWN' and eligible(c) and 8<=c['w_in']<=40 and 3<=c['h_in']<=24 and (not c.get('text','').strip() or re.fullmatch(r'(?:PL|WV|WD|HPDL|MM)-[A-Z0-9]+',c['text'].strip(),re.I))]
    seeds=[c for c in cells.values() if c['kind']=='CABINET']
    def aligned(a,b):
        return abs(a['x0']-b['x0'])<=.6*ppi and abs(a['x1']-b['x1'])<=.6*ppi and 0<=b['y0']-a['y1']<=1.2*ppi
    evidence={c['id']:bool(pulls(c,segments,ppi)) for c in candidates}
    for c in candidates:
        if c['h_in']<=12 and any(aligned(c,s) for s in seeds) and (evidence[c['id']] or c.get('diag_pos',0) or c.get('diag_neg',0)):
            recovered.add(c['id'])
        for b in candidates:
            if aligned(c,b) and evidence[c['id']] and evidence[b['id']] and 15<=(b['y1']-c['y0'])/ppi<=36 and 0<=floor-b['y1']<=8*ppi:
                recovered.update((c['id'],b['id']))
    # Repeated aligned shallow drawer fronts with actual pull or diagonal evidence.
    # Never create a unit from an empty gap or a material label alone.
    for a in candidates:
        chain=[a]
        while True:
            b=next((b for b in sorted(candidates,key=lambda c:c['y0']) if aligned(chain[-1],b) and b not in chain),None)
            if b is None: break
            chain.append(b)
        if len(chain)>=3 and 15<=(chain[-1]['y1']-a['y0'])/ppi<=36 and 0<=floor-chain[-1]['y1']<=8*ppi:
            if all(evidence[c['id']] or c.get('diag_pos',0) or c.get('diag_neg',0) for c in chain):
                recovered.update(c['id'] for c in chain)
    for i in recovered: cells[i].update(kind='CABINET',reason='V3.0 aligned drawer evidence',drawer_stack=True)
    return recovered

def clearance(runs,cells,lab,segments,ppi,texts=()):
    # A blank corridor inside the isolated elevation, not the crop boundary.
    # Require clear physical space for at least six inches across the side;
    # preserve wall, continuation and conflicting depth evidence.
    H,W=lab.shape
    for r in runs:
        if r['side'] not in ('left','right') or r.get('wall_candidate') or r.get('continuation_boundary') or r.get('depth_conflict') or r.get('enclosure'):continue
        if not r['cells'] or not all(cells.get(i,{}).get('kind')=='CABINET' for i in r['cells']):continue
        x=r['edge_x']; sign=1 if r['side']=='right' else -1
        # A nearby continuation can hide an unrecognized partial cabinet. Do not
        # infer exposure from a blank corridor on that side of the assembly.
        if any(re.search(r'CONTINUATION|MATCH\s*LINE',t.text,re.I) and t.y1-t.y0>2*(t.x1-t.x0) and 0<sign*(t.cx-x)<30*ppi for t in texts):
            continue
        a,b=sorted((round(x+sign*.8*ppi),round(x+sign*6*ppi)))
        if a<0 or b>=W or b<=a:continue
        # Reject solid vertical boundaries within the corridor, including thin walls.
        blockers=[]
        for u,v,d,g,w in segments:
            if not d and abs(u[0]-v[0])<1 and a<=u[0]<=b and abs(u[1]-v[1])>=2*ppi:
                blockers.append(sorted((u[1],v[1])))
        rows=[]
        for ex,y,k,n in r['rows']:
            if k=='UNKNOWN' and 0<=y<H and not any(lo<=y<=hi for lo,hi in blockers):
                ids=np.unique(lab[y,a:b+1]); regions=[cells.get(int(i),{}) for i in ids if i>0]
                if regions and all(c.get('kind') in ('OUTSIDE','OPEN') for c in regions): k='OPEN'
            rows.append((ex,y,k,n))
        r['rows']=rows
