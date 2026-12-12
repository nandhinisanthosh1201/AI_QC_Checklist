import re
from collections import defaultdict,Counter
from shape_tags import signature,classify
from generalization import filter_candidates
CAT={'MATERIAL':'MATERIALS','MATERIALS':'MATERIALS','FINISH':'MATERIALS','FINISHES':'MATERIALS','HARDWARE':'HARDWARE'}
def sanitize_page(p):
    removed=p.setdefault('quarantined_schedule_rows',[])
    for t in p.get('tables',[]):
        if t.get('source')!='LEGACY_COMPACT' or t.get('category') not in CAT:continue
        rows=[]
        for r in t['rows']:
            desc=r.get('description','').strip(); reason=None
            if not desc:reason='UNSUPPORTED_EMPTY_LEGACY_DESCRIPTION'
            elif re.search(r'\b(?:REFRIGERATOR|MICROWAVE|ICE MAKER|SOAP DISPENSER|DISHWASHER|COFFEE MAKER)\s*$',desc,re.I) and not re.search(r'\b(?:BRACKET|HINGE|PANEL|TRIM KIT|SUPPORT|PULL|CLIP)\b',desc,re.I):reason='LEGACY_NON_MILLWORK_DESCRIPTION'
            if reason:removed.append(dict(r,category=t['category'],reason=reason))
            else:rows.append(r)
        t['rows']=rows
    p['tables']=[t for t in p.get('tables',[]) if t.get('rows')]

def sanitize(data):
    for p in data['pages']:sanitize_page(p)
    codes={r['label'].upper() for p in data['pages'] for t in p.get('tables',[]) if t['category'] in CAT for r in t['rows'] if r.get('label')}
    invalid={r['label'].upper() for p in data['pages'] for r in p.get('quarantined_schedule_rows',[])}-codes
    if invalid:
        data['known_schedule_labels']=[c for c in data.get('known_schedule_labels',[]) if c not in invalid]
        data['schedule_shape_library']=[r for r in data.get('schedule_shape_library',[]) if r['code'] not in invalid]
        for p in data['pages']:
            p['candidates']=[t for t in p.get('candidates',[]) if t['tag'] not in invalid]
    return data

def drawing_learning(data):
    lib=data.get('schedule_shape_library',[]);cats=defaultdict(set)
    for p in data['pages']:
        for t in p['tables']:
            if t['category'] in CAT:
                for r in t['rows']:
                    if r.get('label'):cats[r['label'].upper()].add(CAT[t['category']])
    missing=set(CAT.values())-{r['category'] for r in lib if r.get('source')=='SCHEDULE'}
    if not missing:return data
    samples=defaultdict(list)
    for p in data['pages']:
        for t in p.get('candidates',[]):
            if t.get('polygon') and len(cats[t['tag']])==1 and t['category'] in missing and t.get('status')=='KNOWN_TAG_CANDIDATE':samples[t['category']].append((p,t))
    learned=[]
    for cat,ss in samples.items():
        # Require independent sheet and code evidence; never self-train a singleton.
        if len({p['page'] for p,t in ss})<2 or len({t['tag'] for p,t in ss})<2:continue
        for p,t in ss:learned.append(dict(code=t['tag'],category=cat,page=p['page'],bbox=t['shape_bbox'],signature=signature(t['polygon']),vertices=len(t['polygon']),source='DRAWING'))
    data['drawing_shape_library']=learned
    for p in data['pages']:
        for t in p.get('candidates',[]):
            if t['category'] not in missing or not t.get('polygon'):continue
            # use independent pages and codes, deduplicate shape profiles for speed
            refs={}
            for r in learned:
                if r['page']==p['page'] or r['code']==t['tag']:continue
                k=(r['category'],tuple(tuple(round(x,1) for x in v) for v in r['signature']))
                refs[k]=r
            pool=list(refs.values())
            if not pool:continue
            c,st,sc=classify(t['polygon'],t['tag'],pool,cats,t.get('shape'))
            if st=='LEARNED_MATCH' and c==t['category']:
                t['shape_match']=st;t['shape_score']=sc;t['shape_evidence_source']='INDEPENDENT_DRAWING_SAMPLES'
    return data
