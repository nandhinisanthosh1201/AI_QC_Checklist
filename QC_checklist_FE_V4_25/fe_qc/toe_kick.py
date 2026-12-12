"""V3.2.3: cabinet FE-side driven toe-kick checks in full-sheet pixel coordinates.
The existing cabinet-end FE tag is the required tag (not a second tag).
Only a closed, floor-level vector strip can receive a green revision cloud.
"""
from collections import defaultdict
import math
import re


def validate_gap(gap, tolerance=1/16, uncertainty=0):
    if gap is None or not math.isfinite(gap): return 'REVIEW'
    error=abs(gap-0.5)
    if error+uncertainty <= tolerance: return 'PASS'
    if error-uncertainty > tolerance: return 'FAIL'
    return 'REVIEW'


def strips(segments, floor, ppi, region, max_gray=.65):
    # Actual vector edges, not inset raster cell boundaries.
    hs=[]; vs=[]
    x0,y0,x1,y1=region
    for a,b,d,g,w in segments or []:
        if d or g>max_gray: continue
        l,r=sorted((a[0],b[0])); t,bot=sorted((a[1],b[1]))
        if l<x0-2 or r>x1+2 or t<y0 or bot>y1: continue
        if bot-t<0.6 and r-l>=5*ppi and floor-8*ppi<=t<=floor+ppi:
            hs.append((l,r,(t+bot)/2))
        elif r-l<0.6 and bot-t>=1.5*ppi and floor-8*ppi<=t<=floor+ppi:
            vs.append(((l+r)/2,t,bot))
    tol=max(.7,.12*ppi)
    # CAD exporters often fragment continuous horizontal lines at unit joints.
    # Require continuous coverage (including small numerical joins) plus both
    # physical end lines; do not create strips just from empty-space geometry.
    def covers(y,l,r):
        spans=sorted((a,b) for a,b,t in hs if abs(t-y)<=tol and b>=l-tol and a<=r+tol)
        pos=l
        for a,b in spans:
            if a>pos+tol: return False
            pos=max(pos,b)
            if pos>=r-tol: return True
        return False
    tops=sorted(set(round(t,2) for _,_,t in hs if 1.5*ppi<=floor-t<=7*ppi))
    bottoms=sorted(set(round(t,2) for _,_,t in hs if abs(t-floor)<=max(2,.6*ppi)))
    candidates=[]
    for t in tops:
        for bt in bottoms:
            if not 1.5*ppi<=bt-t<=7*ppi: continue
            ends=sorted(set(round(x,2) for x,y,end in vs if y<=t+tol and end>=bt-tol))
            for i,l in enumerate(ends):
                for r in reversed(ends[i+1:]):
                    if r-l<5*ppi: break
                    if covers(t,l,r) and covers(bt,l,r):
                        box=(l,t,r,bt)
                        if not any(max(abs(v-w) for v,w in zip(box,c))<=tol for c in candidates): candidates.append(box)
                        break
    # Remove sub-boxes inside the same continuous physical strip.
    return [b for b in candidates if not any(abs(b[1]-c[1])<=tol and abs(b[3]-c[3])<=tol and c[0]<=b[0]+tol and c[2]>=b[2]-tol and c[2]-c[0]>b[2]-b[0]+2*tol for c in candidates)]


def finish_scope(box, texts, ppi):
    """Only notes physically overlapping the strip; nearby wall base notes do not transfer."""
    l,t,r,bt=box
    for tx in texts or []:
        note=' '.join(tx.text.upper().split())
        if not re.search(r'\bBY OTHERS\b',note): continue
        if not (l <= tx.cx <= r and t-0.25*ppi <= tx.cy <= bt+0.25*ppi): continue
        if min(r,tx.x1)-max(l,tx.x0) < .65*(tx.x1-tx.x0): continue
        if re.search(r'\bTOE[ -]?KICK\b',note) and not re.search(r'\bFINISH\b',note): return 'TOE_KICK_BY_OTHERS'
        if re.search(r'\b(BASE FINISH|RUBBER BASE|TOE[ -]?KICK FINISH)\b',note): return 'FINISH_BY_OTHERS'
    return 'MILLWORK_OR_UNSPECIFIED'


def check(e, segments, region, texts=None):
    detail=e['detail']; ppi=detail.get('scale_px_per_in') or 0
    if not ppi or not segments: return [], []
    floor=detail['floor_y_px']; candidates=strips(segments,floor,ppi,region)
    units=[c for c in e['cabinets'] if c['kind']=='CABINET' and 1*ppi<=floor-c['bbox_px'][3]<=8*ppi]
    results=[]; issues=[]
    def overlap(a,b): return max(0,min(a[2],b[2])-max(a[0],b[0]))
    def neighbors(side,edge,unit):
        return [s for s in e['side_checks'] if s['cabinet_face']==side and unit['cabinet_id'] in s.get('cabinet_ids',[s['cabinet_id']]) and abs(s['edge_x_px']-edge)<=1.2*ppi and (unit['zone']!='TALL' or abs(s['height_range_aff_in'][0]-(floor-unit['bbox_px'][3])/ppi)<=1.3)]
    def wall_at(side,edge,unit,ss):
        for cell in detail.get('cells',[]):
            if cell['kind']!='WALL': continue
            x,t,r,b=cell['bbox_px']; u=unit['bbox_px']
            if abs((r if side=='left' else x)-edge)<=(2.0 if any(s['neighbor']=='WALL_CANDIDATE' for s in ss) else 1.25)*ppi and b>=u[3]-ppi and min(b,u[3])-max(t,u[1])>=.6*(u[3]-u[1]): return True
        # A side wall can be a thin pair of full-height vectors rather than a classified cell.
        return False
    def coverage(box, members):
        spans=sorted((max(box[0],u['bbox_px'][0]),min(box[2],u['bbox_px'][2])) for u in members)
        pos=box[0]; covered=0
        for l,r in spans:
            if r>max(l,pos): covered+=r-max(l,pos); pos=max(pos,r)
        return covered/(box[2]-box[0])
    for b in candidates:
        members=[u for u in units if abs(u['bbox_px'][3]-b[1])<=1.25*ppi and overlap(b,u['bbox_px'])>=.45*min(b[2]-b[0],u['bbox_px'][2]-u['bbox_px'][0])]
        if not members or coverage(b,members)<.80: continue
        scope=finish_scope(b,texts,ppi)
        if scope=='TOE_KICK_BY_OTHERS': continue
        pending=[]; start=len(results)
        for side,idx in [('left',0),('right',2)]:
            unit=(min if side=='left' else max)(members,key=lambda u:u['bbox_px'][idx]); u=unit['bbox_px']; edge=u[idx]
            if abs(edge-b[idx])>3*ppi: continue
            ss=neighbors(side,edge,unit)
            # Ignore joints, continuation and confirmed wall contacts even when cabinet QC says VERIFY.
            if wall_at(side,edge,unit,ss) or any(s['neighbor']=='CONTINUATION' or s['expected_fe']=='NOT_REQUIRED' for s in ss): continue
            # Adjacent cabinet outside this strip is not an exposed end.
            if any(v not in members and abs(v['bbox_px'][2 if side=='left' else 0]-edge)<=.65*ppi and abs(v['bbox_px'][3]-u[3])<=ppi for v in units): continue
            exposed=[s for s in ss if s['expected_fe']=='REQUIRED']
            # No positive exposure evidence: no physical end markup. Preserve diagnostic in JSON only.
            if not exposed:
                pending.append((side,unit))
                continue
            s=min(exposed,key=lambda s:abs(s['edge_x_px']-edge)); edge=s['edge_x_px']
            xs=[]
            # Measure the physical bottom compartment, not the entire tall
            # assembly; the CAD end rail may be split at internal divisions.
            reference_top = u[1]
            if unit.get('stack_compartments_px'):
                reference_top = max(reference_top, unit['stack_compartments_px'][-1][1])
            for a,z,d,g,w in segments:
                if d or g>.35 or abs(a[0]-z[0])>.6: continue
                x=(a[0]+z[0])/2; t,bt=sorted((a[1],z[1]))
                if abs(x-edge)<=.65*ppi and bt>=u[3]-ppi and min(bt,u[3])-max(t,reference_top)>=.45*(u[3]-reference_top): xs.append(x)
            xs=sorted(xs,key=lambda x:abs(x-edge))
            cluster=[x for x in xs if abs(x-xs[0])<=.12*ppi] if xs else []
            true_edge=(min(cluster) if side=='left' else max(cluster)) if cluster else None
            gap=None if true_edge is None else ((b[idx]-true_edge) if side=='left' else (true_edge-b[idx]))/ppi
            ambiguity=bool(xs and any(abs(x-xs[0])>.12*ppi for x in xs[1:]))
            scale_ok=detail.get('scale_source','').startswith('dimension_text')
            gs=validate_gap(gap,uncertainty=.03) if scale_ok and not ambiguity else 'REVIEW'
            fs='NOT_APPLICABLE' if scope=='FINISH_BY_OTHERS' else ('PASS' if s['actual_fe'] else 'FAIL') if s['status'] in ('PASS','FAIL') else 'REVIEW'
            status='FAIL' if 'FAIL' in (fs,gs) else 'REVIEW' if 'REVIEW' in (fs,gs) else 'PASS'
            reasons=[]
            if fs=='FAIL': reasons.append('FE NEEDED')
            if gs=='FAIL': reasons.append('0.5 IN SETBACK REQUIRED')
            if fs=='REVIEW' or gs=='REVIEW': reasons.append('VERIFY TOE KICK')
            results.append(dict(side_id=s['side_id'],cabinet_id=unit['cabinet_id'],side=side,bbox_px=list(b),cabinet_edge_px=true_edge,measured_gap_in=round(gap,3) if gap is not None else None,fe_status=fs,gap_status=gs,status=status,message='; '.join(reasons) or 'TOE KICK OK',region=region,scope=scope))
        if len(results)>start:
            for side,unit in pending:
                results.append(dict(side_id=None,cabinet_id=unit['cabinet_id'],side=side,bbox_px=list(b),cabinet_edge_px=None,measured_gap_in=None,fe_status='REVIEW',gap_status='REVIEW',status='REVIEW',message='VERIFY OPPOSITE END EXPOSURE',region=region,scope=scope))
    from .toe_recovery_v419 import recover
    results.extend(recover(e,candidates,segments,region,texts,results))
    # A smaller rectangle nested within a closed floor-level plinth is
    # not a second physical toe kick for the same cabinet end.
    results = [c for c in results if not (c.get('bbox_px') and any(
        v is not c and v.get('bbox_px') and v['cabinet_id']==c['cabinet_id'] and v['side']==c['side']
        and v['bbox_px'][0]<=c['bbox_px'][0]+.15*ppi and v['bbox_px'][1]<=c['bbox_px'][1]+.15*ppi
        and v['bbox_px'][2]>=c['bbox_px'][2]-.15*ppi and v['bbox_px'][3]>=c['bbox_px'][3]-.15*ppi
        and v['bbox_px'][2]-v['bbox_px'][0]>c['bbox_px'][2]-c['bbox_px'][0]+ppi
        for v in results))]
    # FE-required ends without confirmed toe kick geometry need review.
    for u in units:
        for side,idx in [('left',0),('right',2)]:
            edge=u['bbox_px'][idx]; ss=neighbors(side,edge,u)
            if wall_at(side,edge,u,ss) or any(s['neighbor']=='CONTINUATION' or s['expected_fe']=='NOT_REQUIRED' for s in ss): continue
            if any(v is not u and abs(v['bbox_px'][2 if side=='left' else 0]-edge)<=.65*ppi and abs(v['bbox_px'][3]-u['bbox_px'][3])<=ppi for v in units): continue
            if any(c['cabinet_id']==u['cabinet_id'] and c['side']==side for c in results): continue
            if any(abs(u['bbox_px'][3]-b[1])<=1.25*ppi and overlap(b,u['bbox_px'])>=.45*min(b[2]-b[0],u['bbox_px'][2]-u['bbox_px'][0]) and finish_scope(b,texts,ppi)=='TOE_KICK_BY_OTHERS' for b in candidates): continue
            required=[s for s in ss if s['expected_fe']=='REQUIRED']
            if not required: continue
            s=required[0]
            results.append(dict(side_id=s['side_id'],cabinet_id=u['cabinet_id'],side=side,bbox_px=None,anchor_px=[edge,u['bbox_px'][3]],cabinet_edge_px=edge,measured_gap_in=None,fe_status='PASS' if s['actual_fe'] else 'FAIL' if s['status']=='FAIL' else 'REVIEW',gap_status='REVIEW',status='REVIEW',message='VERIFY TOE KICK PRESENCE / SETBACK',region=region,scope='UNCONFIRMED'))
    return results,issues


def draw(out, checks, scale, placed, place, font, cloud):
    import cv2
    groups=defaultdict(list)
    for c in checks:
        key=tuple(round(x,1) for x in c['bbox_px']) if c['bbox_px'] is not None else ('unconfirmed',*c['anchor_px'])
        groups[key].append(c)
    H,W=out.shape[:2]
    for b,items in groups.items():
        status=max((c['status'] for c in items),key=['PASS','REVIEW','FAIL'].index)
        color={'PASS':(0,150,0),'FAIL':(0,0,220),'REVIEW':(0,140,230)}[status]
        if b[0]=='unconfirmed':
            x,r=round(b[1]*scale),round(b[1]*scale); y,bt=round(b[2]*scale),round(b[2]*scale)
        else:
            x,y,r,bt=map(lambda x:round(x*scale),b)
            pad=max(2,round(3*scale)); radius=max(2,round(4*scale))
            cloud(out,x-pad,y-pad,r+pad,bt+pad,color,radius,max(1,round(2*scale)))
            placed.append((x-pad-radius,y-pad-radius,r-x+2*(pad+radius),bt-y+2*(pad+radius)))
        if status=='PASS': continue
        for c in items:
            if c['status']=='PASS': continue
            anchor=(x if c['side']=='left' else r,(y+bt)//2)
            lines=['TK '+c['side'].upper(),*c['message'].split('; ')]
            f=.32*scale; sizes=[cv2.getTextSize(t,font,f,1)[0] for t in lines]; bw=max(w for w,h in sizes)+12; bh=sum(h+6 for w,h in sizes)+6
            region=tuple(round(v*scale) for v in c['region'])
            bx,by,bw,bh=place((anchor[0]+10,bt+12,bw,bh),placed,H,region,anchor,W)
            placed.append((bx,by,bw,bh)); cv2.rectangle(out,(bx,by),(bx+bw,by+bh),(255,255,255),-1);cv2.rectangle(out,(bx,by),(bx+bw,by+bh),color,1)
            yy=by+3
            for t,(_,h) in zip(lines,sizes):
                yy+=h+6;cv2.putText(out,t,(bx+5,yy),font,f,color,1,cv2.LINE_AA)
            cv2.line(out,anchor,(bx,by+bh//2),color,1,cv2.LINE_AA)
