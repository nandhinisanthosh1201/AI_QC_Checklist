"""Evidence-first adjacency. Unlabelled geometry is not proof of a side wall."""
import re
from collections import Counter
from . import config as C

WALL = re.compile(r'\b(?:COLUMN|PILASTER|CHASE|SIDE WALL|WALL RETURN|CONCRETE WALL|FURRED WALL)\b')
OPEN = re.compile(r'\b(?:OPEN(?: TO| BELOW| UNDER)?|KNEE SPACE|KNEE CLEARANCE|WALL FINISH|BACKSPLASH|TILE|PAINT|MIRROR|GLAZING|CUBBIES BY OTHERS|TEACHER WORKSTATION)\b')
PANEL = re.compile(r'\b(?:FINISHED END PANEL|FINISHED PANEL|WATERFALL PANEL)\b')

def neighbor(lab,cells,cid,x_start,y,step,reach,cont_texts,strips=(),equip=()):
    from .sides import _labelled_equipment
    ppi=reach/C.NEIGHBOR_REACH_IN
    for distance in range(1,reach+1):
        x=x_start+step*distance
        if not 0<=x<lab.shape[1]: return 'UNKNOWN',None
        k=int(lab[y,x]); c=cells.get(k)
        if not c or k==cid or c['kind'] in ('TRIM','BUBBLE'): continue
        kind=c['kind']; txt=c.get('text','').upper()
        if kind=='CABINET': return kind,k
        if kind.startswith('EQUIPMENT'): return kind,k
        # Back-wall finishes cannot prove a side wall; labels must belong to the adjacent region.
        if kind=='WALL' and WALL.search(txt) and not OPEN.search(txt): return 'WALL',k
        if kind=='PANEL' and PANEL.search(txt): return 'PANEL',k
        if kind in ('OPEN','OUTSIDE','UNKNOWN'):
            eq=_labelled_equipment(lab,cells,cid,x_start,step,reach,equip)
            if eq: return eq,k
            if OPEN.search(txt) and kind!='OUTSIDE': return 'OPEN',k
        # A narrow strip, VIF dimension, empty drawing margin or large unmarked cell is ambiguous.
        return 'UNKNOWN',k
    return 'UNKNOWN',None

def evaluate(run,cells,ppi,floor_y):
    from .sides import evaluate_run
    rows=sorted({r[1]:r for r in run['rows']}.values(),key=lambda r:r[1]); span=max(1,run['y1']-run['y0']+1)
    groups=[]
    for x,y,k,n in rows:
        if groups and groups[-1]['kind']==k and y==groups[-1]['y1']+1: groups[-1]['y1']=y
        else: groups.append({'kind':k,'y0':y,'y1':y})
    for g in groups: g['length_in']=round((g['y1']-g['y0']+1)/ppi,3)
    exposed={'OPEN','EQUIPMENT_REMOVABLE','EQUIPMENT_PERMANENT'}
    longest=0; start=prev=None
    for _,y,k,_ in rows:
        if k in exposed:
            if prev is None or y!=prev+1: start=y
            longest=max(longest,y-start+1); prev=y
        else: prev=None
    e=evaluate_run(run,cells,ppi,floor_y)
    e.update(intervals=groups,coverage=round(len(rows)/span,3),continuous_exposure_in=round(longest/ppi,3))
    unknown=any(r[2] in ('UNKNOWN','DEPTH','CONTINUATION') for r in rows)
    if longest/ppi>=C.EXPOSED_MIN_IN:
        # Positive exposure is sufficient even when another segment is unknown.
        counts=Counter(r[2] for r in rows if r[2] in exposed); dom=counts.most_common(1)[0][0]
        e.update(expected_fe='REQUIRED',neighbor=dom,exposure='PARTIAL' if longest<span else 'EXPOSED',rule_ids=[{'OPEN':'FE-01' if run['side']=='left' else 'FE-02','EQUIPMENT_REMOVABLE':'FE-07','EQUIPMENT_PERMANENT':'FE-08'}[dom]])
        if longest<span: e['rule_ids'].append('FE-09')
        e['notes']=['Continuous supported exposure meets threshold.']
    elif unknown or len(rows)/span<.95 or longest:
        e.update(expected_fe='VERIFY',neighbor='UNKNOWN',exposure='VERIFY',rule_ids=['FE-09'],notes=['Unresolved adjacency or sub-threshold exposure; verify physical side condition.'])
    elif rows and all(r[2] in ('CABINET','WALL','PANEL') for r in rows):
        e['notes']=['Concealing adjacency across sampled edge; cabinet depth and wall projection remain elevation-only.']
    else: e.update(expected_fe='VERIFY',neighbor='UNKNOWN',exposure='VERIFY')
    return e
