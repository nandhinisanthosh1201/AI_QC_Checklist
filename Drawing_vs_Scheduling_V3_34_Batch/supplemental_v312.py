"""Native PDF evidence for explicit multi-sheet callouts and descriptive notes."""
from page_cache import text as cached_text, drawings as cached_drawings, scoped
import re
from collections import defaultdict
import pymupdf as pdf

SHEET=r'(?:[A-Z]*\d+(?:\.\d+)+|[A-Z]{1,8}\.\d+|[SD]\d+)'
PLACEHOLDER=re.compile(r'(?<![A-Z0-9_.-])([A-Z]{1,8}[-_.]X+(?:\.X+)*)(?![A-Z0-9_-]|\.[A-Z0-9])',re.I)
DISCIPLINE=re.compile(r'\b(?:PLUMBING|MECHANICAL|ELECTRICAL|ARCHITECTURAL|STRUCTURAL|FIXTURES?|SPECIFICATIONS?|SINK|FAUCET)\b',re.I)
LINK=re.compile(r'\b(?:SEE|FROM|REFER|PER|PAGES?)\b',re.I)
PENDING=re.compile(r'\b(?:PLEASE PROVIDE|PLEASE CONFIRM|TO BE DETERMINED|PENDING|T\.?B\.?D\.?)\b',re.I)

def split_sheets(s):
    parts=s.upper().split('/')
    return parts if 2<=len(parts)<=4 and len(set(parts))==len(parts) and all(re.fullmatch(SHEET,x) for x in parts) else []

def supplement(data, doc):
    from legacy_drawing import get_display_words,get_display_drawings
    from view_geometry import owner
    if len(doc)!=len(data['pages']):raise ValueError('PDF page count does not match extraction')
    targets=defaultdict(list); sheets=set(); codes={t['tag'] for p in data['pages'] for t in p['candidates']}; known=set(data.get('known_schedule_labels',[])); notes=defaultdict(list); events=[]
    for p in data['pages']:
        sh=str(p['sheet_id']).upper();sheets.add(sh)
        for v in p['views']:
            if v.get('view_id'):targets[(sh,str(v['view_id']).upper())].append(v['id'])
    for page,info in zip(doc,data['pages']):
        blocks=cached_text(page,'dict')['blocks']; n=info['page']
        for b in blocks:
            ls=[(' '.join(s['text'] for s in l['spans']),pdf.Rect(l['bbox'])*page.rotation_matrix) for l in b.get('lines',[])]
            for i,(line,r) in enumerate(ls):
                context=' '.join(t for t,_ in ls[max(0,i-2):i+2])
                if info['page_role']!='DRAWING' and PENDING.search(context):
                    for match in PLACEHOLDER.finditer(line.upper()):
                        code=match[1]
                        if code in codes-known:notes[code].append(dict(page=n,text=context[:500]))
                for ref in info['references']:
                    if ref.get('target_candidates') or str(ref.get('target_sheet','')).upper() in sheets:continue
                    q=pdf.Rect(ref['bbox'])
                    if q.width<1.5*q.height or not r.intersects(q):continue
                    if ref['reference'].upper() in line.upper() and DISCIPLINE.search(context) and LINK.search(context):
                        ref['reference_type']='EXTERNAL_DESCRIPTIVE_NOTE';ref['descriptive_reference_evidence']=context[:500]
        if info['page_role']!='DRAWING':continue
        words=get_display_words(page); combined=[w for w in words if split_sheets(w[4])]
        if not combined:continue
        exclusions=[pdf.Rect(t['bbox']) for t in info['tables'] if t.get('bbox')]+[pdf.Rect(t['bbox']) for t in info.get('regions',[]) if t.get('bbox')]+[pdf.Rect(r) for r in info.get('legacy_schedule_hints',[])]
        for path in get_display_drawings(page):
            r=path.get('rect')
            if not r or not (9<=r.width<=max(65,min(page.rect.width,page.rect.height)*.055) and 9<=r.height<=max(65,min(page.rect.width,page.rect.height)*.055) and .65<=r.width/r.height<=1.5):continue
            if not any(it[0]=='c' for it in path.get('items',[])):continue
            center=(r.tl+r.br)*.5
            if any(q.contains(center) for q in exclusions):continue
            if not any(r.contains((pdf.Rect(w[:4]).tl+pdf.Rect(w[:4]).br)*.5) for w in combined):continue
            ws=sorted([w for w in words if r.contains((pdf.Rect(w[:4]).tl+pdf.Rect(w[:4]).br)*.5)],key=lambda w:(w[1],w[0]))
            if len(ws)!=2:continue
            a,b=(w[4].upper() for w in ws); parts=split_sheets(b)
            if not re.fullmatch(r'[A-Z0-9]{1,3}',a) or not parts or not all(sh in sheets for sh in parts):continue
            for sh in parts:
                ref=a+'/'+sh
                if any(x['reference'].upper()==ref and pdf.Rect(x['bbox']).intersects(r) for x in info['references']):continue
                ts=targets[(sh,a)];src=owner(info,r)
                info['references'].append(dict(reference=ref,target_view=a,target_sheet=sh,bbox=list(r),source_view=src,target_candidates=ts,status='RESOLVED_CANDIDATE' if len(ts)==1 and src else 'REVIEW_REQUIRED',v312_only=True,combined_reference=a+'/'+b))
                events.append(dict(page=n,reference=ref,combined_reference=a+'/'+b,source_view=src,target_candidates=ts))
    data['explicit_placeholder_evidence']={c:rows for c,rows in notes.items()};data.setdefault('v312_supplemental_references',[]).extend(events)
    return data
