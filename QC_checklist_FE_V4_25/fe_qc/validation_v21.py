"""Conservative structural profiles and bounded assembly recovery. No FE tag is a cabinet feature."""
import re, math
from collections import defaultdict

EXCLUDE=re.compile(r'\b(?:DOOR|WINDOW|MIRROR|GLAZING|TILE|EQUIPMENT|EQ|ICE|REF|DW|MW|WALL FINISH|ROLLER WINDOW SHADE)\b[^\n]{0,35}\b(?:BY OTHERS|B/O)\b|\b(?:OPEN KNEE|KNEE SPACE|OPEN TO WALL|OPEN BEYOND)\b',re.I)
SHELF=re.compile(r'\b(?:ADJ(?:USTABLE)?|FIXED)(?:\s+SHELF(?:VES)?)?\b',re.I)

def eligible(c):
    w,h=c['w_in'],c['h_in']
    fill=c['area_px']/max(1,(c['x1']-c['x0']+1)*(c['y1']-c['y0']+1))
    return (c['kind'] in ('CABINET','UNKNOWN','OPEN') and not c.get('touches_border') and
            not (c['kind']=='OPEN' and c['reason'].startswith('label')) and not EXCLUDE.search(c.get('text','')) and
            6<=w<=60 and 3<=h<=100 and fill>=.65)

def fragmented_swing(segments,cells,lab):
    """Fit same-slope fragment families to a line; require opposing diagonals spanning a face."""
    buckets=defaultdict(list)
    for a,b,dashed,gray,width in segments:
        dx=b[0]-a[0]; dy=b[1]-a[1]
        if min(abs(dx),abs(dy))<1.5 or not .15<=abs(dy/dx)<=6: continue
        x,y=map(round,((a[0]+b[0])/2,(a[1]+b[1])/2))
        if 0<=y<lab.shape[0] and 0<=x<lab.shape[1]:
            cid=int(lab[y,x]); buckets[cid].append((a,b))
    for cid,c in cells.items():
        if not eligible(c): continue
        w=c['x1']-c['x0']; h=c['y1']-c['y0']; tol=max(3,.09*min(w,h)); groups=[]
        for a,b in buckets[cid]:
            slope=(b[1]-a[1])/(b[0]-a[0]); inter=a[1]-slope*(a[0]-c['x0'])
            group=next((g for g in groups if abs(math.atan(g[0])-math.atan(slope))<.06 and abs(g[1]-inter)<tol),None)
            if group is None: groups.append([slope,inter,[a,b]])
            else: group[2].extend((a,b))
        lines=[]
        for slope,inter,pts in groups:
            a=min(pts,key=lambda p:p[0]); b=max(pts,key=lambda p:p[0])
            if abs(b[0]-a[0])>=.55*w and abs(b[1]-a[1])>=.23*h: lines.append((a,b,slope))
        for a,b,s in lines:
            for d,e,t in lines:
                if s*t>=0: continue
                for p,q,r,u in ((a,b,d,e),(b,a,e,d)):
                    if math.dist(p,r)<=2*tol and abs(q[1]-u[1])>=.55*h and abs(q[0]-u[0])<=2*tol:
                        if abs(p[0]-q[0])>=.65*w and all(min(abs(z[0]-c['x0']),abs(z[0]-c['x1']))<=2*tol for z in (p,q,r,u)):
                            c['vector_swing']=True

def validate(cells, vector=False, ppi=3.4):
    seeds=[]; candidates=[]; rejected=[]
    for c in cells.values():
        orig=c['kind']; text=c.get('text',''); c['original_kind']=orig
        if not eligible(c):
            if orig=='CABINET': c['kind']='UNKNOWN'; c['reason']='V2.1: excluded or insufficient enclosure'; rejected.append(c['id'])
            continue
        swing=c.get('vector_swing',False) if vector else (c.get('diag_pos',0)>0 and c.get('diag_neg',0)>0 and c.get('diag_len',0)>=.5*min(c['x1']-c['x0'],c['y1']-c['y0']))
        # ADJ and FIXED are common standalone CAD shelf labels; require enclosed face and no exclusion.
        shelf=bool(SHELF.search(text)) and c['h_in']>=6
        if swing or shelf:
            c['kind']='CABINET'; c['reason']='V2.1 enclosure + '+('paired swing' if swing else 'shelf annotation'); c['validated_seed']=True; seeds.append(c)
        else:
            if orig=='CABINET': c['kind']='UNKNOWN'; c['reason']='V2.1 insufficient independent evidence'; rejected.append(c['id'])
            if c['kind']=='UNKNOWN': candidates.append(c)
    # One hop only: two direct seeds on opposing sides, or aligned short drawer front vertically adjacent.
    def overlap(a,b,axis):
        lo,hi=axis+'0',axis+'1'; return max(0,min(a[hi],b[hi])-max(a[lo],b[lo]))/max(1,a[hi]-a[lo],b[hi]-b[lo])
    for c in candidates:
        if EXCLUDE.search(c.get('text','')): continue
        left=[]; right=[]; vertical=[]
        for s in seeds:
            if overlap(c,s,'y')>=.85:
                if 0<=c['x0']-s['x1']<=1.5*ppi: left.append(s)
                if 0<=s['x0']-c['x1']<=1.5*ppi: right.append(s)
            if overlap(c,s,'x')>=.88 and (0<=c['y0']-s['y1']<=.8*ppi or 0<=s['y0']-c['y1']<=.8*ppi): vertical.append(s)
        # No material-only or blank full-size recovery between cabinets (could be appliance opening).
        if c['h_in']<=12 and c['w_in']>=8 and vertical and (c.get('diag_pos',0)>0 and c.get('diag_neg',0)>0):
            c['kind']='CABINET'; c['reason']='V2.1 aligned drawer face + diagonal evidence + direct seed'; c['assembly_seed_ids']=[s['id'] for s in vertical]
    return [i for i in rejected if cells[i]['kind']!='CABINET']
