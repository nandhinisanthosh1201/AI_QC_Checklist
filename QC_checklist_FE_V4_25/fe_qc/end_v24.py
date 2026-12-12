"""Conservative physical wall candidates and continuous same-profile end runs."""
from statistics import median


def wall_candidates(runs, cells, strips, ppi, floor_y):
    """A full-height wall-like cell + close continuous scribe is stronger than a
    background finish label. Elevation alone cannot establish wall projection.
    Change OPEN to UNKNOWN, not WALL, until the plan confirms concealment.
    """
    for r in runs:
        if r['side'] not in ('left','right') or not r['rows']: continue
        x=r['edge_x']; a,b=r['y0'],r['y1']; height=max(1,b-a+1)
        if any(k not in ('OPEN','UNKNOWN') for _,_,k,_ in r['rows']): continue
        for c in cells.values():
            if c['kind']!='WALL' or c.get('text','').strip(): continue
            if c['h_in']<48 or not 2<=c['w_in']<=14: continue
            if abs(c['y1']-floor_y)>2*ppi or c['y0']>a-6*ppi: continue
            gap=x-c['x1'] if r['side']=='left' else c['x0']-x
            if not 0<=gap<=2*ppi: continue
            if min(b,c['y1'])-max(a,c['y0'])<.95*height-1: continue
            scribe=next((s for s in strips if not s.get('grey') and s['x1']-s['x0']<=2*ppi and abs((s['x1'] if r['side']=='left' else s['x0'])-x)<=.5*ppi and min(b,s['y1'])-max(a,s['y0'])>=.95*height-1),None)
            if not scribe: continue
            r['rows']=[(ex,y,'UNKNOWN',c['id']) for ex,y,k,n in r['rows']]
            r['wall_candidate']={'cell_id':c['id'],'gap_in':round(gap/ppi,2),'wall_bbox':[c[k] for k in ('x0','y0','x1','y1')],'scribe_bbox':[scribe[k] for k in ('x0','y0','x1','y1')]}
            break


def consolidate(runs, units, cells, strips, ppi):
    """Merge contiguous exterior runs only with a shared continuous strip and
    comparable repeated cabinet-cell profiles. Retain every member ID. Does
    not merge across differing door heights or equipment conditions."""
    byid={u['cabinet_id']:u for u in units}
    def profile(r):
        cs=[cells[i] for i in r['cells'] if i in cells and cells[i]['kind']=='CABINET']
        if not cs: return None
        return median(c['w_in'] for c in cs),median(c['h_in'] for c in cs)
    def kind(r):
        ks={row[2] for row in r['rows']}
        if ks=={'OPEN'}: return 'OPEN'
        if ks=={'UNKNOWN'} and r.get('wall_candidate'): return ('WALL_CANDIDATE',r['wall_candidate']['cell_id'])
        return None
    def compatible(a,b):
        if a['side']!=b['side'] or not kind(a) or kind(a)!=kind(b): return False
        if abs(a['edge_x']-b['edge_x'])>.25*ppi: return False
        if not 0<=b['y0']-a['y1']-1<=1.25*ppi: return False
        pa,pb=profile(a),profile(b)
        if not pa or not pb or any(not .85<=x/y<=1.18 for x,y in zip(pa,pb)): return False
        ua,ub=byid[a['cabinet_id']],byid[b['cabinet_id']]
        if min(ua['x1'],ub['x1'])-max(ua['x0'],ub['x0'])<.9*min(ua['x1']-ua['x0'],ub['x1']-ub['x0']): return False
        return any(not s.get('grey') and s['x1']-s['x0']<=2*ppi and s['x0']-.5*ppi<=a['edge_x']<=s['x1']+.5*ppi and s['y0']<=a['y0']+.5*ppi and s['y1']>=b['y1']-.5*ppi for s in strips)
    result=[]
    for r in sorted(runs,key=lambda r:(r['side'],r['edge_x'],r['y0'])):
        prev=next((a for a in reversed(result) if compatible(a,r)),None)
        if prev is None: result.append(r); continue
        prev['cabinet_ids']=list(dict.fromkeys(prev.get('cabinet_ids',[prev['cabinet_id']])+r.get('cabinet_ids',[r['cabinet_id']])))
        prev['cells']=list(dict.fromkeys(prev['cells']+r['cells']))
        prev['rows']+=r['rows']; prev['y1']=r['y1']
        prev['label']=' / '.join(prev['cabinet_ids'])+' '+prev['side']+' continuous end'
        prev['consolidated']=True
    return result
