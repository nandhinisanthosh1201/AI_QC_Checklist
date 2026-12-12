"""Equipment leader evidence and distinct enclosure faces (experimental)."""
import re, math
from .cabinets import zone_of

def equipment_leaders(cells,texts,segments,ppi,floor):
    hits=[]
    for t in texts:
        if not re.fullmatch(r'(?:REF(?:RIGERATOR)?[- ]?\d*|DW[- ]?\d*|DISHWASHER)\s+BY OTHERS',t.text.strip(),re.I): continue
        for a,b,d,g,w in segments or []:
            if d or g>.3 or abs(a[1]-b[1])>2: continue
            a,b=sorted((a,b))
            if not 0<=a[0]-t.x1<=2*ppi or abs(a[1]-t.cy)>ppi: continue
            for c,e,dd,gg,ww in segments:
                if dd or gg>.3: continue
                for start,end in ((c,e),(e,c)):
                    if math.dist(start,b)>2 or not 1*ppi<=end[1]-start[1]<=12*ppi: continue
                    for cell in cells.values():
                        if cell['kind'] not in ('CABINET','UNKNOWN','EQUIPMENT_REMOVABLE'): continue
                        if not 12<=cell['w_in']<=48 or not 18<=cell['h_in']<=48: continue
                        if abs(cell['y1']-floor)>2*ppi: continue
                        if cell['x0']+ppi<=end[0]<=cell['x1']-ppi and abs(cell['y0']-end[1])<=4*ppi:
                            cell.update(kind='EQUIPMENT_REMOVABLE',reason='V2.5 explicit by-others equipment leader to floor opening')
                            hits.append(cell['id'])
    return list(dict.fromkeys(hits))

def floating_walls(runs,cells,ppi,floor):
    for r in runs:
        if r.get('wall_candidate') or r['side'] not in ('left','right') or floor-r['y1']<4*ppi: continue
        if not r['rows'] or any(k not in ('OPEN','UNKNOWN') for _,_,k,_ in r['rows']): continue
        for c in cells.values():
            if c['kind']!='WALL' or c.get('text','').strip() or not 2<=c['w_in']<=14 or c['h_in']<48: continue
            gap=r['edge_x']-c['x1'] if r['side']=='left' else c['x0']-r['edge_x']
            if 0<=gap<=2*ppi and abs(c['y1']-floor)<=2*ppi and c['y0']<=r['y0']-6*ppi:
                r['rows']=[(x,y,'UNKNOWN',c['id']) for x,y,k,n in r['rows']]
                r['wall_candidate']={'cell_id':c['id'],'gap_in':round(gap/ppi,2),'wall_bbox':[c[k] for k in ('x0','y0','x1','y1')],'floating':True}; break

def enclosure_faces(cells,units,runs,ids,ppi,floor,texts):
    # Both flanking narrow panels must be independently detected, floor-reaching,
    # and share the equipment height. A local material tag supports millwork scope.
    for cid in ids:
        c=cells[cid]; panels={}
        for side in ('left','right'):
            for p in cells.values():
                if p['kind']!='PANEL' or not .5<=p['w_in']<=3: continue
                gap=c['x0']-p['x1'] if side=='left' else p['x0']-c['x1']
                if 0<=gap<=ppi and abs(p['y0']-c['y0'])<=ppi and abs(p['y1']-c['y1'])<=ppi: panels[side]=p; break
        if len(panels)!=2: continue
        if not any(re.fullmatch(r'(?:PL|WV|WD|HPDL)-?[A-Z0-9]+',t.text.strip(),re.I) and c['x0']-4*ppi<=t.cx<=c['x1']+24*ppi and floor-8*ppi<=t.cy<=floor+15*ppi for t in texts): continue
        for side,p in panels.items():
            uid=f'ENC-{cid}-{side[0].upper()}'; box={k:p[k] for k in ('x0','y0','x1','y1')}; zone=zone_of(box,floor,ppi)
            units.append(dict(cabinet_id=uid,kind='PANEL',zone=zone,cells=[p['id']],**box))
            inner='right' if side=='left' else 'left'; x=p['x1'] if inner=='right' else p['x0']
            def add(face,x,a,b,kind,n):
                runs.append(dict(side=face,edge_x=x,zone=zone,cabinet_id=uid,label='Equipment enclosure panel '+face+' face',y0=a,y1=b,rows=[(x,y,kind,n) for y in range(a,b+1)],cells=[p['id']],enclosure=True))
            add(inner,x,p['y0'],p['y1'],'EQUIPMENT_REMOVABLE',cid)
            # Outer panel face bordering a labelled open knee space below the cabinet.
            outer=side; x=p['x0'] if side=='left' else p['x1']
            for o in cells.values():
                if o['kind']!='OPEN' or not re.search(r'OPEN\s+TO\s+(?:THE\s+)?WALL',o.get('text',''),re.I): continue
                gap=p['x0']-o['x1'] if side=='left' else o['x0']-p['x1']
                if not 0<=gap<=ppi: continue
                adjacent=[u for u in units if u.get('kind','CABINET')=='CABINET' and abs((u['x1'] if side=='left' else u['x0'])-x)<=2*ppi and min(u['y1'],p['y1'])>max(u['y0'],p['y0'])]
                a=max([p['y0'],o['y0']]+[u['y1']+1 for u in adjacent]); b=min(p['y1'],o['y1'])
                if b-a>=4*ppi: add(outer,x,a,b,'OPEN',o['id'])
                # Existing cabinet face against panel remains uncertain (depth not known).
                break
