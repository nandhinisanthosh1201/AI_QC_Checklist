"""Recover closed plinth geometry when the cabinet above is only partially detected.
FE labels are used only after geometric detection, never to create a strip.
"""
from .fe_detect import is_fe_text
from .toe_kick import validate_gap, finish_scope

def recover(e, candidates, segments, region, texts, existing):
    ppi=e['detail']['scale_px_per_in']; floor=e['detail']['floor_y_px']; out=[]
    for b in candidates:
        l,t,r,bt=b; width=r-l
        if any(c.get('bbox_px') and abs(c['bbox_px'][1]-t)<.5*ppi and min(r,c['bbox_px'][2])-max(l,c['bbox_px'][0])>.5*width for c in existing+out):continue
        seeds=[u for u in e['cabinets'] if u['kind']=='CABINET' and abs(u['bbox_px'][3]-t)<.5*ppi and min(r,u['bbox_px'][2])-max(l,u['bbox_px'][0])>=.35*width]
        if not seeds:continue
        u=max(seeds,key=lambda u:min(r,u['bbox_px'][2])-max(l,u['bbox_px'][0]))
        if width<1.25*(u['bbox_px'][2]-u['bbox_px'][0]):continue
        scope=finish_scope(b,texts,ppi)
        if scope=='TOE_KICK_BY_OTHERS':continue
        # Confirm an outer rail ending at the strip top, extending through the
        # cabinet above. Require a crossbar across the entire recovered width.
        rails=[]; cross=False
        for a,z,d,g,w in segments:
            if d or g>.65:continue
            x0,x1=sorted((a[0],z[0])); y0,y1=sorted((a[1],z[1]))
            if x1-x0<.6 and abs(y1-t)<.35*ppi and y1-y0>=10*ppi:rails.append((x0,y0))
            if y1-y0<.6 and abs(y0-t)<.35*ppi and x0<=l+.4*ppi and x1>=r-.4*ppi:cross=True
        if not cross:continue
        for side,edge in [('left',l),('right',r)]:
            if any(s['cabinet_face']==side and s['neighbor']=='WALL' and abs(s['edge_x_px']-edge)<=2*ppi for s in e['side_checks']):continue
            if any(s['cabinet_id']==u['cabinet_id'] and s['cabinet_face']==side and s['expected_fe']=='NOT_REQUIRED' and any('full-height wall beside' in n for n in s.get('notes',[])) for s in e['side_checks']):continue
            opts=[(x,y) for x,y in rails if abs(x-edge)<=1.2*ppi]
            if not opts:continue
            x,y=min(opts,key=lambda q:abs(q[0]-edge))
            # Local FE label must sit on the exterior of this physical end,
            # within the bottom compartment, not on a different stacked unit.
            tags=[q for q in texts or [] if is_fe_text(q.text) and y<=q.cy<=t and 0<=((q.cx-x) if side=='right' else (x-q.cx))<=4*ppi]
            gap=(x-edge if side=='right' else edge-x)/ppi
            gs=validate_gap(gap,uncertainty=.03) if e['detail']['scale_source'].startswith('dimension_text') else 'REVIEW'
            fs='PASS' if tags else 'REVIEW'
            status='FAIL' if gs=='FAIL' else 'PASS' if gs==fs=='PASS' else 'REVIEW'
            out.append(dict(side_id=None,cabinet_id=u['cabinet_id'],side=side,bbox_px=list(b),cabinet_edge_px=x,measured_gap_in=round(gap,3),fe_status=fs,gap_status=gs,status=status,message='TOE KICK OK' if status=='PASS' else 'VERIFY RECOVERED TOE KICK / SETBACK',region=region,scope=scope,geometry_recovered=True,fe_evidence=[q.as_dict() for q in tags]))
    return out
