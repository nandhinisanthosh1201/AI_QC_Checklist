"""Evidence-gated geometry recovery and mixed-component adjacency (V4.7).
No project identifiers or FE tags are used to recover components.
"""
import re
from .validation_v21 import eligible, EXCLUDE

ID = re.compile(r'\b\d{1,4}(?:\.\d{1,4}){2,}\b')
FINISH = re.compile(r'\b(?:PL|WV|WD|LM|HPDL)-[A-Z0-9]+\b',re.I)

def recover_simple(cells, segments, ppi):
    if ppi<=0: return []
    seeds=[c for c in cells.values() if c['kind']=='CABINET']
    out=[]
    for c in cells.values():
        if c['kind']!='UNKNOWN' or not eligible(c) or not (10<=c['h_in']<=84 and 8<=c['w_in']<=60): continue
        txt=c.get('text','')
        if EXCLUDE.search(txt): continue
        x0,y0,x1,y1=(c[k] for k in ('x0','y0','x1','y1'))
        # Short upright native pull, well inside the enclosure, never an edge.
        pulls=[]
        for a,b,d,g,w in segments:
            x=(a[0]+b[0])/2; lo,hi=sorted((a[1],b[1]))
            if not d and g<=.4 and abs(a[0]-b[0])<=.12*ppi and 2*ppi<=hi-lo<=10*ppi and x0+.7*ppi<x<x1-.7*ppi and y0+.7*ppi<lo<hi<y1-.7*ppi:
                pulls.append((x,lo,hi))
        if not pulls: continue
        aligned=any((abs(s['x0']-x0)<=.75*ppi and abs(s['x1']-x1)<=.75*ppi and min(abs(s['y0']-y1),abs(y0-s['y1']))<=1.5*ppi) or (abs(s['y0']-y0)<=.75*ppi and abs(s['y1']-y1)<=.75*ppi and min(abs(s['x0']-x1),abs(x0-s['x1']))<=1.5*ppi) for s in seeds)
        if not (ID.search(txt) and (FINISH.search(txt) or aligned)): continue
        c.update(kind='CABINET',reason='V4.7 enclosure + internal upright pull + component ID and finish/alignment')
        out.append(c['id'])
    return out

def exclude_scope(cells):
    removed=[]
    for c in cells.values():
        if c['kind']=='CABINET' and EXCLUDE.search(c.get('text','')):
            c.update(kind='UNKNOWN',reason='V4.7 explicit non-casework or open-space scope; not cabinet')
            removed.append(c['id'])
    return removed

def reconcile_mixed(runs, units, ppi):
    """Only suppress a side if the union of adjacent eligible component spans covers it.
    Partial coverage remains unresolved, not silently concealed.
    """
    if ppi<=0:return
    kinds={'CABINET','SINK_CASEWORK'}
    by={u['cabinet_id']:u for u in units}
    for r in runs:
        u=by.get(r['cabinet_id']); e=r['eval']
        if not u or u.get('kind','CABINET') not in kinds or r['side'] not in ('left','right') or r.get('depth_conflict') or r.get('enclosure') or r.get('continuation_boundary'):continue
        if e.get('neighbor') not in ('OPEN','UNKNOWN','CABINET','WALL_CANDIDATE'):continue
        if any(k in ('EQUIPMENT_REMOVABLE','EQUIPMENT_PERMANENT','DEPTH') for _,_,k,_ in r.get('rows',[])):continue
        x=r['edge_x']; a,b=r['y0'],r['y1']; spans=[]
        for v in units:
            if v is u or v.get('kind','CABINET') not in kinds:continue
            gap=v['x0']-x if r['side']=='right' else x-v['x1']
            if not -.25*ppi<=gap<=.75*ppi:continue
            if (r['side']=='right' and v['x1']<=x) or (r['side']=='left' and v['x0']>=x):continue
            lo,hi=max(a,v['y0']),min(b,v['y1'])
            if hi>lo:spans.append((lo,hi,v['cabinet_id']))
        if not spans:continue
        cursor=a; covered=0
        for lo,hi,_ in sorted(spans):
            if lo>cursor+.25*ppi:break
            covered+=max(0,hi-max(lo,cursor));cursor=max(cursor,hi)
        if cursor>=b-.25*ppi and covered>=b-a-.5*ppi:
            e.update(expected_fe='NOT_REQUIRED',neighbor='CABINET',exposure='CONCEALED',rule_ids=['FE-06'],continuous_exposure_in=0,exposure_by_neighbor_in={'CABINET':round((b-a)/ppi,3)})
            e.setdefault('notes',[]).append('V4.7 adjacent component spans cover full side; elevation continuation inferred.')
            r['v40_resolved']=True
        elif e.get('expected_fe')=='REQUIRED' and any(hi-lo>=.5*ppi for lo,hi,_ in spans):
            e.update(expected_fe='VERIFY',neighbor='UNKNOWN',exposure='VERIFY')
            e.setdefault('notes',[]).append('V4.7 partial shared boundary; verify remaining exposed span and depth.')

def filter_dimensions(segments,texts,ppi):
    """Remove only thin dimension axes corroborated by numeric labels and crossing ticks.
    Keep original segments/text for scale; do not remove extension lines blindly.
    """
    if ppi<=0:return segments,0
    numeric=[t for t in texts if re.fullmatch(r'\s*\d+(?:[\s\d/\.\-]*)(?:["\u2033]|\s*(?:VIF|CLR|AFF))?\s*',t.text,re.I)]
    ticks=[]
    for a,b,d,g,w in segments:
        dx,dy=abs(a[0]-b[0]),abs(a[1]-b[1])
        if not d and .1*ppi<=dx<=1.2*ppi and .1*ppi<=dy<=1.2*ppi and .4<=dx/dy<=2.5:ticks.append(((a[0]+b[0])/2,(a[1]+b[1])/2))
    out=[];removed=0
    for s in segments:
        a,b,d,g,w=s; dx,dy=abs(a[0]-b[0]),abs(a[1]-b[1]); horizontal=dy<=.1*ppi and dx>=4*ppi; vertical=dx<=.1*ppi and dy>=4*ppi
        if not (horizontal or vertical) or d or w>max(1,.12*ppi):out.append(s);continue
        axis=0 if horizontal else 1; perp=1-axis; lo,hi=sorted((a[axis],b[axis])); q=(a[perp]+b[perp])/2
        ts=[t for t in ticks if abs(t[perp]-q)<=.35*ppi and lo-.35*ppi<=t[axis]<=hi+.35*ppi]
        if len(ts)>=2 and max(t[axis] for t in ts)-min(t[axis] for t in ts)>=.8*(hi-lo) and any(lo<= (t.cx,t.cy)[axis]<=hi and abs((t.cx,t.cy)[perp]-q)<=1.5*ppi for t in numeric):removed+=1
        else:out.append(s)
    return out,removed
