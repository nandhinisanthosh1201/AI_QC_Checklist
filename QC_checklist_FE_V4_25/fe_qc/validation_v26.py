"""Standalone drawer-stack recovery from repeated native pull geometry."""
from .validation_v21 import eligible

def pulls(c, segments, ppi):
    lines=[]
    for a,b,d,g,w in segments:
        if d or g>.3 or abs(a[1]-b[1])>.7: continue
        x0,x1=sorted((a[0],b[0])); y=(a[1]+b[1])/2
        if not (c['x0']+.5*ppi<x0<x1<c['x1']-.5*ppi and c['y0']+.2*ppi<y<c['y1']-.2*ppi): continue
        if not 2*ppi<=x1-x0<=8*ppi: continue
        if abs((x0+x1)/2-(c['x0']+c['x1'])/2)>.2*(c['x1']-c['x0']): continue
        if y-c['y0']>min(3*ppi,.6*(c['y1']-c['y0'])): continue
        lines.append((x0,x1,y))
    return [(a[0],a[1],(a[2]+b[2])/2) for a in lines for b in lines if .15*ppi<=b[2]-a[2]<=.8*ppi and abs(a[0]-b[0])<.15*ppi and abs(a[1]-b[1])<.15*ppi]

def recover_drawers(cells, segments, ppi, floor):
    candidates=[c for c in cells.values() if c['kind']=='UNKNOWN' and eligible(c) and 8<=c['w_in']<=36 and 3<=c['h_in']<=24 and not c.get('text','').strip()]
    evidence={c['id']:pulls(c,segments,ppi) for c in candidates}
    candidates=sorted([c for c in candidates if evidence[c['id']]],key=lambda c:c['y0'])
    def aligned(a,b):
        return (0<b['y0']-a['y1']<=1.2*ppi and abs(a['x0']-b['x0'])<=.4*ppi and abs(a['x1']-b['x1'])<=.4*ppi and any(abs(p[0]-q[0])<=.4*ppi and abs(p[1]-q[1])<=.4*ppi for p in evidence[a['id']] for q in evidence[b['id']]))
    recovered=set()
    for a in candidates:
        for b in candidates:
            if not aligned(a,b) or max(a['h_in'],b['h_in'])>10: continue
            for c in candidates:
                if not aligned(b,c) or not 15<=(c['y1']-a['y0'])/ppi<=36 or not 0<=floor-c['y1']<=8*ppi: continue
                for m in (a,b,c):
                    m.update(kind='CABINET',reason='V2.6 aligned three-face drawer stack with repeated paired pull lines',drawer_stack=True)
                    recovered.add(m['id'])
    return sorted(recovered)

def bounded_clearance(runs, cells, segments, texts, lab, ppi, floor):
    """Resolve a blank side corridor for a recovered drawer stack only when
    a farther elevation boundary and floor enclose the corridor. Never use FE."""
    for r in runs:
        if r['side'] not in ('left','right') or not r['rows'] or not all(cells[i].get('drawer_stack') for i in r['cells']): continue
        if r.get('wall_candidate') or any(k!='UNKNOWN' for _,_,k,_ in r['rows']): continue
        x=r['edge_x']; a,b=r['y0'],r['y1']; sign=1 if r['side']=='right' else -1
        vertical=[]
        for u,v,d,g,w in segments:
            if d or g>.3 or abs(u[0]-v[0])>.7: continue
            xx=(u[0]+v[0])/2; lo,hi=sorted((u[1],v[1])); gap=sign*(xx-x)/ppi
            if 4<=gap<=36 and lo<=a-6*ppi and hi>=floor-ppi:
                vertical.append((gap,xx))
        if not vertical: continue
        gap,xx=min(vertical); l,h=sorted((x,xx)); left,right=int(l+.6*ppi),int(h-.6*ppi)
        if not 0<=left<right<lab.shape[1]: continue
        if not any('WALL FINISH' in t.text.upper() and t.cy<a and abs(t.cx-x)<120*ppi for t in texts): continue
        if not any(not d and g<.3 and abs(u[1]-v[1])<1 and abs(u[1]-floor)<ppi and min(u[0],v[0])<=l and max(u[0],v[0])>=h for u,v,d,g,w in segments): continue
        # Reject intervening physical geometry (dimension and reference lines included conservatively).
        if any(not d and g<.3 and min(u[0],v[0])>=left and max(u[0],v[0])<=right and min(u[1],v[1])<=b and max(u[1],v[1])>=a and abs(u[1]-v[1])>=4*ppi for u,v,d,g,w in segments): continue
        if any(cells.get(int(i),{}).get('kind') not in ('OUTSIDE','OPEN',None) for i in set(lab[a:b+1,left:right].ravel())): continue
        r['rows']=[(ex,y,'OPEN',n) for ex,y,k,n in r['rows']]
        r['bounded_clearance_in']=round(gap,2)
