"""Architectural break symbols and reference linework, independent of FE tags."""
import math

def detect_breaks(segments, ppi):
    tol=max(1.5,.12*ppi)
    diagonals=[]; vertical=[]
    for i,(a,b,d,g,w) in enumerate(segments):
        if d or g>.3:continue
        if a[1]>b[1]:a,b=b,a
        dx=b[0]-a[0];dy=b[1]-a[1]
        if abs(dx)<=tol and dy>=3*ppi:vertical.append((a,b,i))
        elif .5*ppi<=abs(dx)<=4*ppi and .35*ppi<=dy<=3*ppi:diagonals.append((a,b,i,dx))
    out=[]
    for a,b,i,dx in diagonals:
        for c,d,j,dx2 in diagonals:
            if dx*dx2>=0 or math.dist(b,c)>tol or not 1.5<=abs(dx2/dx)<=2.6:continue
            for e,f,k,dx3 in diagonals:
                if dx*dx3<=0 or math.dist(d,e)>tol or abs(f[0]-a[0])>tol:continue
                if not .65<=abs(dx3/dx)<=1.5:continue
                above=[q for q in vertical if abs(q[0][0]-a[0])<=tol and abs(q[1][1]-a[1])<=tol]
                below=[q for q in vertical if abs(q[0][0]-f[0])<=tol and abs(q[0][1]-f[1])<=tol]
                if not above or not below:continue
                out.append(dict(x=(a[0]+f[0])/2,y0=min(q[0][1] for q in above),y1=max(q[1][1] for q in below),indices=[i,j,k]))
    return out

def filter_scope(segments,ppi):
    breaks=detect_breaks(segments,ppi)
    if not breaks:return segments,[],0
    excluded={i for q in breaks for i in q['indices']}
    # A break in the architectural outline plus a separate pale swing layer
    # is evidence of a reference elevation behind active scope. Keep dark
    # geometry and all text; do not infer active cabinetry from pale swings.
    pale=[i for i,(a,b,d,g,w) in enumerate(segments) if g>=.5]
    swing=sum(1 for i in pale if min(abs(segments[i][0][0]-segments[i][1][0]),abs(segments[i][0][1]-segments[i][1][1]))>2*ppi)
    if swing>=4:excluded.update(pale)
    return [s for i,s in enumerate(segments) if i not in excluded],breaks,len(excluded)-3*len(breaks)

def recover_benches(units,runs,cells,segments,ppi,floor,breaks,pale_removed):
    """Recover low finished enclosures with a recessed base and projecting cap.

    Only active dark geometry is used. FE tags are not detection evidence.
    """
    import re
    from .resolve_v40 import _split, _covers
    hs,vs,_,_=_split(segments,ppi)
    if not breaks or not pale_removed:return []
    recovered=[]
    for c in cells.values():
        l,t,r,b=[c[k] for k in ('x0','y0','x1','y1')]
        if c['kind']!='UNKNOWN' or not re.search(r'\bPL-[A-Z]\b',c.get('text','')):continue
        if not (18*ppi<=r-l<=72*ppi and 10*ppi<=b-t<=16*ppi and 2*ppi<=floor-b<=6*ppi):continue
        if any(min(r,u['x1'])-max(l,u['x0'])>ppi and min(b,u['y1'])-max(t,u['y0'])>ppi for u in units):continue
        if not (_covers(hs,t,l,r,.65*ppi) and _covers(hs,b,l,r,.65*ppi)):continue
        if not all(_covers([(a,z,xx) for xx,a,z in vs],x,t,b,.65*ppi) for x in (l,r)):continue
        cap=any(t-2*ppi<=y<t-.35*ppi and a<=l and z>=r for a,z,y in hs)
        bases=[(x,a,z) for x,a,z in vs if l+1*ppi<x<r-1*ppi and abs(a-b)<.65*ppi and abs(z-floor)<.65*ppi]
        if not cap or len(bases)<2:continue
        bl=min(q[0] for q in bases);br=max(q[0] for q in bases)
        if not _covers(hs,floor,bl,br,.5*ppi):continue
        cid=f'BEN-{len(units)+1:02d}';u=dict(cabinet_id=cid,kind='BENCH',zone='BASE',x0=l,y0=t,x1=r,y1=b,cells=[c['id']]);units.append(u)
        for side,x in [('left',l),('right',r)]:
            runs.append(dict(cabinet_id=cid,side=side,zone='BASE',edge_x=x,y0=t,y1=b,cells=[c['id']],rows=[],eval=dict(neighbor='OPEN',expected_fe='REQUIRED',exposure='EXPOSED',rule_ids=['FE-01'],exposure_by_neighbor_in={'OPEN':round((b-t)/ppi,2)},notes=['V4.24 active low bench enclosure with recessed base and cap'])))
        recovered.append(dict(cabinet_id=cid,bbox_px=[l,t,r,b],compartments=[],recovered_cells=[c['id']]))
    return recovered
