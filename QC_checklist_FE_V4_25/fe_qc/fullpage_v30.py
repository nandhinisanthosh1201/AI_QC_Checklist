"""Analyze isolated views in local coordinates; translate QC geometry back to sheet pixels."""
import dataclasses
import numpy as np
from .ocr import Text

def analyze(img,view,texts,segments,analyser,strict=True):
    x,y,x1,y1=view['region']; crop=img[y:y1,x:x1].copy()
    local=[Text(t.text,t.conf,t.x0-x,t.y0-y,t.x1-x,t.y1-y) for t in texts if x<=t.cx<x1 and y<=t.cy<y1]
    seg=[((a[0]-x,a[1]-y),(b[0]-x,b[1]-y),d,g,w) for a,b,d,g,w in (segments or []) if min(a[0],b[0])<x1 and max(a[0],b[0])>=x and min(a[1],b[1])<y1 and max(a[1],b[1])>=y]
    v=dict(view,region=[0,0,crop.shape[1],crop.shape[0]])
    v['_hardware_rows']=[dict(r,cx=r['cx']-x,cy=r['cy']-y) for r in view.get('_hardware_rows',[])]
    res,issues=analyser(crop,v,local,seg,strict=strict)
    if res is None:return res,issues
    viz=res['_viz']; viz['offset']=(x,y); viz['region']=(x,y,x1,y1)
    # Keep raster labels local, but all reported geometry is sheet-relative.
    def bbox(b): return [b[0]+x,b[1]+y,b[2]+x,b[3]+y]
    for c in res['cabinets']:
        c['bbox_px']=bbox(c['bbox_px'])
        c['stack_compartments_px']=[bbox(b) for b in c.get('stack_compartments_px',[])]
    for c in res['detail'].get('stack_recovery',[]):
        c['bbox_px']=bbox(c['bbox_px']); c['compartments']=[bbox(b) for b in c['compartments']]
        if 'old_bbox' in c: c['old_bbox']=bbox(c['old_bbox'])
    for c in res['detail']['cells']: c['bbox_px']=bbox(c['bbox_px'])
    for c in res['detail'].get('door_screen', []): c['bbox_px']=bbox(c['bbox_px'])
    res['detail']['floor_y_px']+=y
    for k in ('walls_from_vif_dimension_x','section_lines_ignored_x','cabinet_joints_from_dimensions_x','upper_cabinet_joints_from_dimensions_x'):
        # Some diagnostic arrays carry structured evidence, kept local if not scalar.
        if isinstance(res['detail'].get(k),list) and all(isinstance(i,(int,float)) for i in res['detail'][k]):res['detail'][k]=[i+x for i in res['detail'][k]]
    res['detail']['view_origin_px']=[x,y]
    for r in res['side_checks']:
        r['edge_x_px']+=x
        for g in r.get('adjacency_intervals',[]): g['y0']+=y;g['y1']+=y
        for t in r['fe_evidence']:t['bbox']=bbox(t['bbox'])
    for t in res['unassigned_fe']:t['bbox']=bbox(t['bbox'])
    for c in viz['units']:
        for k in ('x0','x1'):c[k]+=x
        for k in ('y0','y1'):c[k]+=y
    for r in viz['runs']:
        for k in ('edge_x','x0','x1'):
            if k in r:r[k]+=x
        for k in ('y0','y1','edge_y'):
            if k in r:r[k]+=y
        r['rows']=[(row[0]+x,row[1]+y,*row[2:]) for row in r.get('rows',[])]
        r['fe_tags']=[Text(t.text,t.conf,t.x0+x,t.y0+y,t.x1+x,t.y1+y) for t in r['fe_tags']]
    viz['unassigned']=[Text(t.text,t.conf,t.x0+x,t.y0+y,t.x1+x,t.y1+y) for t in viz['unassigned']]
    f=viz['floor'];f['x0']+=x;f['x1']+=x;f['y']+=y
    return res,issues
