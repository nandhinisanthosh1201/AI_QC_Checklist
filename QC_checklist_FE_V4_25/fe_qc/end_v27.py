"""Conservative built-in microwave housing and continuation evidence."""
import re
from .cabinets import zone_of

def continuation(runs,texts,segments,ppi):
    notes=[t for t in texts if re.search(r'CONTINUATION|MATCH\s*LINE',t.text,re.I) and t.y1-t.y0>2*(t.x1-t.x0)]
    for r in runs:
        if r['side'] not in ('left','right'): continue
        x=r['edge_x']; sign=1 if r['side']=='right' else -1
        if not any(0<sign*(t.cx-x)<8*ppi for t in notes): continue
        if not any(abs(a[0]-b[0])<1 and abs(a[0]-x)<ppi and abs(a[1]-b[1])>=4*ppi for a,b,d,g,w in segments): continue
        r['rows']=[(ex,y,'CONTINUATION',None) for ex,y,k,n in r['rows']]
        r['continuation_boundary']=True

def microwave_housing(cells,units,runs,ppi,floor,texts,lab):
    for c in list(cells.values()):
        if c['kind']!='EQUIPMENT_PERMANENT' or not re.search(r'\b(?:MW[- ]?\d+|MICROWAVE)\b',c.get('text',''),re.I): continue
        if not 15<=c['w_in']<=36 or not 8<=c['h_in']<=24: continue
        def aligned(b): return abs(b['x0']-c['x0'])<=1.5*ppi and abs(b['x1']-c['x1'])<=1.5*ppi
        below=next((b for b in cells.values() if b['kind']=='UNKNOWN' and aligned(b) and 0<b['y0']-c['y1']<=3*ppi and 6<=b['h_in']<=24 and re.search(r'\b(?:PL|WV|WD|HPDL)-[A-Z0-9]+\b',b.get('text',''),re.I)),None)
        above=next((u for u in units if u.get('kind','CABINET')=='CABINET' and aligned(u) and 0<c['y0']-u['y1']<=3*ppi),None)
        if not below or not above: continue
        # Explicit adjacent equipment spanning the lower housing face.
        fridge=next((b for b in cells.values() if b['kind']=='EQUIPMENT_REMOVABLE' and (0<=c['x0']-b['x1']<=3*ppi or 0<=b['x0']-c['x1']<=3*ppi) and b['y0']<=c['y0'] and b['y1']>=below['y1']),None)
        if not fridge: continue
        x0,x1=above['x0'],above['x1']; y0,y1=c['y0'],below['y1']; uid='HOUSING-'+str(c['id']); zone=zone_of(dict(x0=x0,x1=x1,y0=y0,y1=y1),floor,ppi)
        units.append(dict(cabinet_id=uid,kind='PANEL',zone=zone,cells=[c['id'],below['id']],x0=x0,x1=x1,y0=y0,y1=y1))
        def add(side,x,a,b,kind,n):
            runs.append(dict(side=side,edge_x=x,zone=zone,cabinet_id=uid,label='Built-in microwave housing '+side,cells=[c['id'],below['id']],y0=a,y1=b,rows=[(x,y,kind,n) for y in range(a,b+1)],enclosure=True))
        side='left' if fridge['x1']<=c['x0'] else 'right'
        other='right' if side=='left' else 'left'
        edge=x0 if side=='left' else x1
        opposite=x1 if side=='left' else x0
        add(side,edge,c['y1']+1,y1,'EQUIPMENT_REMOVABLE',fridge['id'])
        import numpy as np
        sign=1 if other=='right' else -1
        a,b=sorted((opposite+sign*ppi,opposite+sign*4*ppi))
        ids=set(np.unique(lab[y0:y1+1,max(0,int(a)):min(lab.shape[1],int(b))]))
        blocking=any(cells.get(int(i),{}).get('kind') in ('CABINET','WALL','PANEL','EQUIPMENT_REMOVABLE','EQUIPMENT_PERMANENT') for i in ids)
        evidence=any(re.search(r'WALL FINISH|BACKSPLASH|UNDER CABINET LIGHT|BY OTHERS',t.text,re.I) and 0<sign*(t.cx-opposite)<80*ppi and y0-ppi<=t.cy<=y1+ppi for t in texts)
        add(other,opposite,y0,y1,'OPEN' if evidence and not blocking else 'UNKNOWN',None)
