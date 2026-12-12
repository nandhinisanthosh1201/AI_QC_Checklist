"""Phase 2 native drawing candidate extraction; no final QC decisions.
Coordinates: displayed PDF points. Phase 1B.3 native schedule extraction unchanged.
"""
from page_cache import text as cached_text, drawings as cached_drawings, scoped
import argparse,json,re,time
from page_cache import measured
from pathlib import Path
from collections import defaultdict,Counter
import pymupdf as pdf
import phase1b_schedule_extractor as schedule
import legacy_drawing as legacy
from shape_tags import extract_shapes, learn_shapes
from view_geometry import physical_titles, owner
from relationship_recovery import recover, locator
from generalization import output_root, filter_candidates, normalize_orientation, restore_coordinates
from generalization_v311 import sanitize_page, sanitize, drawing_learning
from native_enclosures import refine_page
from generalized_extraction import recover_tables, merge_tables, sheet_identity, module_identity, note_context, native_lines

PAT=re.compile(r'^[A-Z]{1,8}[-_.][A-Z0-9]+(?:[.][A-Z0-9]+)*$')
SHEET_REF=r'(?:[A-Z]*\d+(?:\.\d+)+|[A-Z]{1,8}\.\d+|[SD]\d+)'; REF=re.compile(r'^([A-Z0-9]{1,3})/('+SHEET_REF+r')$')
SCHEDULE_CATEGORIES={'MATERIAL','MATERIALS','HARDWARE','FINISH','FINISHES'}
def norm(s): return re.sub(r'\s*([-_.])\s*',r'\1',' '.join(s.upper().split()))
def box(r): return [round(x,3) for x in r]
def center(r):return (r.tl+r.br)*.5
def dump(path,data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding='utf-8')
def kind(title):
    if re.search(r'\bPLAN SECTION\b',title,re.I):return 'PLAN_SECTION'
    for k in ('SECTION','DETAIL','ELEVATION','PLAN'):
        if re.search(r'\b'+k+r'\b',title,re.I):return k
    return 'UNKNOWN'
def route(common,local,uncertain):
    if local:return 'GROUP_BASED'
    if uncertain:return 'REVIEW_REQUIRED'
    if common:return 'COMMON_SCHEDULE'
    return 'REVIEW_REQUIRED'
def separate_compact_categories(p,tables):
    """Split compact adapter rows by the preceding heading in the same table band.
    Keep non-millwork rows as excluded-category evidence, never material/hardware.
    """
    heads=[]
    for b in cached_text(p,'dict')['blocks']:
        for line in b.get('lines',[]):
            title=' '.join(''.join(sp['text'] for sp in line['spans']).upper().split())
            m=re.fullmatch(r'(MATERIALS?|HARDWARE|FINISH(?:ES)?|EQUIPMENT|PLUMBING|ACCESSORIES|APPLIANCES)(?: SCHEDULE)?(?: \([^)]*\))?',title)
            if m and title not in ('FINISH','FINISHES'):heads.append((pdf.Rect(line['bbox'])*p.rotation_matrix,m[1],title))
    out=[]
    for t in tables:
        if t.get('source')!='LEGACY_COMPACT':out.append(t);continue
        bound=pdf.Rect(t['bbox']); groups=defaultdict(list)
        for row in t['rows']:
            q=pdf.Rect(row['label_bbox']) if row.get('label_bbox') else None
            opts=[(h,cat,title) for h,cat,title in heads if q and bound.contains(center(h)) and h.y1<=q.y0+1]
            h,cat,title=max(opts,key=lambda z:z[0].y1) if opts else (None,t['category'],'')
            if cat in ('EQUIPMENT','PLUMBING','ACCESSORIES','APPLIANCES'):
                row=dict(row,scope='BY_OTHERS' if 'BY OTHERS' in title else 'OUTSIDE_QC_CATEGORY')
                groups[(cat,title)].append(row)
            else:groups[(t['category'],t.get('title',''))].append(row)
        for (cat,title),rows in groups.items():out.append(dict(t,category=cat,title=title,rows=rows))
    return out

def page_info(p):
    blocks, _=schedule.page_data(p)
    # Avoid expensive schedule geometry on pages lacking any schedule heading evidence.
    heading=any(re.search(r"\b(MATERIALS?|HARDWARE|HDWE|FINISH(?:ES)?|EQUIPMENT|PLUMBING|ACCESSORIES|APPLIANCES)\b",s,re.I) and len(s.split())<=5 for r,ls in blocks for s in ls)
    index_hint=any(len(ls)>=3 and re.fullmatch(r"MODULE\s*#?",ls[0],re.I) and re.fullmatch(r"SHEET\s*#?",ls[1],re.I) for r,ls in blocks)
    tables,index,regions,warnings=schedule.extract_page(p) if heading or index_hint else ([],[],[],[])
    words=legacy.get_display_words(p)
    # Existing title helper uses unrotated blocks; use display-oriented page copy for rotated sheets.
    if p.rotation:
        with pdf.open() as tmp:
            q=tmp.new_page(width=p.rect.width,height=p.rect.height)
            q.show_pdf_page(q.rect,p.parent,p.number)
            tb=legacy.extract_sheet_title_block(q,p.number+1)
            views=legacy.detect_view_titles_from_page(q,p.number+1)
    else:
        tb=legacy.extract_sheet_title_block(p,p.number+1);views=legacy.detect_view_titles_from_page(p,p.number+1)
    for r,lines in blocks:
        if lines!=['SHEET NUMBER']:continue
        opts=[(w[1]-r.y1,-w[0],w[4]) for w in words if r.y1-2<=w[1]<=r.y1+max(100,r.height*12) and w[0]>=r.x0-20 and re.fullmatch(r'[A-Z]*\d+(?:[.-][A-Z0-9]+)*',w[4],re.I)]
        if opts:tb['sheet_id']=min(opts)[2]
    # Recover separate title-number text from the left edge of the title band.
    for v in views:
        if v.get('view_id'):continue
        x,y,_,b=v['bbox']
        opts=[(abs(w[0]-x)+abs(w[3]-b)*.3,w[4].upper()) for w in words if x-80<=w[0]<=x+5 and y-40<=w[1]<=b and w[3]<=b+5 and re.fullmatch(r'(?:[A-Z][0-9]?|[0-9]{1,3}|KP[0-9]?)',w[4],re.I) and w[3]-w[1]>=12]
        if opts:v['view_id']=min(opts)[1]
    views=physical_titles(p,views)
    tb['sheet_id'],sheet_evidence=sheet_identity(p,tb['sheet_id'])
    tb['mod_number']=module_identity(p,tb['mod_number'])
    # Old compact parser is diagnostic only: never silently add its labels to Phase 1B.3 registry.
    hints=[]
    if views and any(re.fullmatch(r'MATERIALS?|HARDWARE|HDWE|FINISH',s,re.I) for r,ls in blocks for s in ls):
        t=legacy.extract_table_data_from_page(p)
        if t:
            bounds=[t[1],t[7],t[2],t[8]]
            for sec in t[0]:
                rows=[]
                for row in sec['rows']:
                    code=row['code']
                    if not code:continue
                    matches=[w for w in t[6] if norm(w[4])==norm(code) and w[0]<=t[1]+50]
                    if len(matches)!=1 or not re.fullmatch(r'[A-Z]{1,8}[-_.][A-Z0-9]+(?:[.][A-Z0-9]+)*',norm(code)):continue
                    if any(norm(r.get('label',''))==norm(code) and r.get('label_bbox') and pdf.Rect(r['label_bbox']).intersects(pdf.Rect(matches[0][:4])) for tab in tables for r in tab['rows']):continue
                    rows.append(dict(label=code,description=row['description'],label_bbox=list(matches[0][:4]) if len(matches)==1 else None,scope='UNSPECIFIED',status='LEGACY_CANDIDATE'))
                if rows:tables.append(dict(category=sec['section_header'],bbox=bounds,rows=rows,source='LEGACY_COMPACT',status='EXTRACTED'))
            hints.append(bounds)
    tables=separate_compact_categories(p,tables)
    recovered=recover_tables(p) if heading else []
    tables=merge_tables(tables,recovered)
    if recovered:
        regions.extend(dict(kind='schedule',title=t['title'],bbox=t['bbox']) for t in recovered)
        if all(t['status']=='EXTRACTED' for t in recovered):
            warnings=[w for w in warnings if not w.startswith('Possible compact schedule')]
        for t in recovered:
            if t['status']!='EXTRACTED':warnings.append('Ambiguous grid termination: '+t['category'])
    for v in views:
        if str(v.get('view_id') or '').upper()=='KEY' and v.get('view_title','').upper()=='PLAN':v['view_title']='KEY PLAN'
    return dict(page=p.number+1,sheet_id=tb['sheet_id'],mod_number=tb['mod_number'],scope=tb['scope'],sheet_identity_evidence=sheet_evidence,views=views,tables=tables,header_grid_tables=len(recovered),index=index,regions=regions,warnings=warnings,legacy_schedule_hints=hints,schedule_heading_evidence=any(re.fullmatch(r'(?:QTY[.]?\s+)?(?:MATERIALS?|HARDWARE|HDWE|FINISH(?:ES)?)(?:\s+SCHEDULE)?', ' '.join(s.upper().split())) for r,ls in blocks for s in ls))
def extract(p,info,known,nonlabels,library=None,known_categories=None):
    words=legacy.get_display_words(p);paths=legacy.get_display_drawings(p)
    exclusions=[pdf.Rect(t['bbox']) for t in info['tables']]+[pdf.Rect(t['bbox']) for t in info['regions']]+[pdf.Rect(r) for r in info['legacy_schedule_hints']]
    candidates=extract_shapes(p,words,exclusions,known,norm,owner,info,library,known_categories)
    refs=[]
    # Word occurrences plus bounded adjacent joins within the same PDF text line.
    lines=defaultdict(list)
    for w in words:lines[(w[5],w[6])].append(w)
    for ws in lines.values():
        ws.sort(key=lambda w:w[7]);context=' '.join(w[4] for w in ws)
        for i,w in enumerate(ws):
            r=pdf.Rect(w[:4])
            m=REF.fullmatch(w[4].upper())
            if m and 'ARCH REF' not in context.upper() and not any(q.contains(center(r)) for q in exclusions):
                ref=dict(reference=w[4],target_view=m[1],target_sheet=m[2],bbox=box(r),source_view=owner(info,r),reference_origin="TEXT")
                if re.search(r'\b(?:PLUMBING|MECHANICAL|ELECTRICAL|ARCHITECTURAL|STRUCTURAL|FIXTURE|SPECIFICATION)\b',context,re.I) and re.search(r'\b(?:SEE|FROM|REFER|PER|ON|PAGES?)\b',context,re.I):
                    ref['descriptive_reference_evidence']=context
                refs.append(ref)
    # All circular bubble occurrences, not just one per view. No prefix sheet matching.
    for path in paths:
        r=path.get('rect')
        if not r or not (9<=r.width<=max(65,min(p.rect.width,p.rect.height)*.055) and 9<=r.height<=max(65,min(p.rect.width,p.rect.height)*.055) and .65<=r.width/r.height<=1.5) or not (any(i[0]=='c' for i in path.get('items',[])) or path.get('closePath') or len(path.get('items',[]))>=3):continue
        if any(q.contains(center(r)) for q in exclusions):continue
        ws=sorted([w for w in words if r.contains(center(pdf.Rect(w[:4])))],key=lambda w:(w[1],w[0]))
        texts=[w[4].upper() for w in ws]
        if len(texts)!=2:continue
        for a,b in zip(texts,texts[1:]):
            if re.fullmatch(r'[A-Z0-9]{1,3}',a) and re.fullmatch(SHEET_REF,b):refs.append(dict(reference=a+'/'+b,target_view=a,target_sheet=b,bbox=box(r),source_view=owner(info,r),reference_origin="GRAPHICAL_BUBBLE"))
    # Secondary exact text search: split codes are possible usage, never PASS.
    for ws in lines.values():
        ws.sort(key=lambda w:w[0])
        for i in range(len(ws)):
            for count in (2,3,4,5):
                part=ws[i:i+count]
                if len(part)!=count:continue
                if any(b[0]-a[2]>max(3,(a[3]-a[1])*.7) for a,b in zip(part,part[1:])):continue
                code=norm(' '.join(w[4] for w in part));cats=(known_categories or {}).get(code,set())
                if code not in known or len(cats)!=1:continue
                q=pdf.Rect(part[0][:4])
                for w in part[1:]:q|=pdf.Rect(w[:4])
                if any(e.intersects(q) for e in exclusions) or q.x1>p.rect.width*.91 or q.y1>p.rect.height*.97:continue
                if any(t['tag']==code and pdf.Rect(t['bbox']).intersects(q) for t in candidates):continue
                candidates.append(dict(tag=code,raw_text=' '.join(w[4] for w in part),bbox=box(q),shape_bbox=box(q),polygon=[],view_id=owner(info,q),shape=None,category=next(iter(cats)),status='KNOWN_TAG_CANDIDATE',flags=['SECONDARY_TEXT_SEARCH'],shape_match='SHAPE_UNVERIFIED',shape_score=None))
    unique=[]
    similar=[r for r,t,_ in native_lines(p) if re.fullmatch(r'\(?SIM(?:ILAR)?\)?\.?',t,re.I)]
    for ref in sorted(refs,key=lambda r:r.get("reference_origin")!="GRAPHICAL_BUBBLE"):
        q=pdf.Rect(ref['bbox'])
        if any(abs(center(r)-center(q))<=max(q.width,q.height)*1.25 for r in similar):ref['similar_reference']=True
        if any(ref['reference']==x['reference'] and pdf.Rect(x['bbox']).intersects(pdf.Rect(ref['bbox'])) for x in unique):continue
        unique.append(ref)
    # Only positively identified descriptive native notes are excluded.
    # Unverified standalone tags remain possible usage evidence.
    excluded=[]; kept=[]
    for t in candidates:
        ev=note_context(p,t)
        if ev:excluded.append(dict(t,note_evidence=ev))
        else:kept.append(t)
    info['excluded_general_notes']=excluded
    return kept,unique

@scoped
def run(path,out,annotate):
    start=time.monotonic();root=output_root(out,path);root.mkdir(parents=True,exist_ok=True)
    stage={}; tick=time.monotonic()
    with pdf.open(path) as doc:
        # Remove editable review annotations from in-memory extraction copy only.
        annotation_counts={}
        for p in doc:
            annots=list(p.annots() or [])
            if annots:annotation_counts[p.number+1]=len(annots)
            for a in annots:p.delete_annot(a)
        orientations={}
        for p in doc:
            old, matrix=normalize_orientation(p)
            if matrix is not None:orientations[p.number+1]=(old,matrix)
        stage['prepare']=time.monotonic()-tick; tick=time.monotonic()
        pages=[]; page_timings=[]
        for p in doc:
            print(f'INDEX START {p.number+1}/{len(doc)}',flush=True)
            pt=time.monotonic();info=page_info(p);sanitize_page(info);pages.append(info)
            page_timings.append({'page':p.number+1,'sheet':info['sheet_id'],'index_seconds':time.monotonic()-pt})
            print('Index',p.number+1,info['sheet_id'],len(info['tables']),len(info['views']),flush=True)
        stage['page_index']=time.monotonic()-tick; tick=time.monotonic()
        index={r['sheet'].upper():r['description'] for p in pages for r in p['index']}
        for p in pages:
            desc=index.get(p['sheet_id'].upper(),'');p['index_description']=desc
            explicit_non=bool(re.search(r'COVER SHEET|TABLE OF CONTENTS|SPECIFICATIONS|RFI SCHEDULE',desc,re.I))
            if explicit_non or (p['tables'] and not p['views']) or not p['views'] and not desc:p['page_role']='SCHEDULE_OR_PRELIMINARY'
            elif p['views'] or desc:p['page_role']='DRAWING'
            else:p['page_role']='UNCLASSIFIED'
            for j,v in enumerate(p['views']):v['id']=f"{p['page']}:{j+1}";v['type']=kind(v['view_title'])
            relevant_tables=[t for t in p['tables'] if t['category'] in SCHEDULE_CATEGORIES and t['rows']]
            p['schedule_role']='LOCAL' if relevant_tables and p['page_role']=='DRAWING' else 'COMMON_CANDIDATE' if relevant_tables else 'NONE'
        common=[p['page'] for p in pages if p['schedule_role']=='COMMON_CANDIDATE'];local=[p['page'] for p in pages if p['schedule_role']=='LOCAL'];hints=[p['page'] for p in pages if p['legacy_schedule_hints']]
        uncertain=bool(hints or any(p['warnings'] and p['page_role']=='DRAWING' for p in pages))
        method=route(common,local,uncertain)
        suggested_method='GROUP_BASED' if local or hints else 'COMMON_SCHEDULE' if common else 'REVIEW_REQUIRED'
        known={norm(r['label']) for p in pages for t in p['tables'] if t['category'] in SCHEDULE_CATEGORIES for r in t['rows'] if r.get('label')}
        external_codes={norm(r['label']) for p in pages for t in p['tables'] if t['category'] not in SCHEDULE_CATEGORIES for r in t['rows'] if r.get('label')}-known
        nonlabels={norm(c) for p in pages for t in p['tables'] for r in t['rows'] for c in r.get('nonlabel_code_candidates',[])}
        groups=[];current=[]
        for p in pages:
            if p['page_role']!='DRAWING':continue
            if current and any(legacy._is_group_start_view_title(v['view_title']) for v in p['views']):groups.append(current);current=[]
            current.append(p['page'])
        if current:groups.append(current)
        targets=defaultdict(list)
        for p in pages:
            for v in p['views']:
                if v.get('view_id'):targets[(p['sheet_id'].upper(),str(v['view_id']).upper())].append(v['id'])
        stage['routing']=time.monotonic()-tick; tick=time.monotonic()
        print('STAGE shape learning',flush=True)
        library=[]; known_categories=defaultdict(set)
        for p,info in zip(doc,pages):
            pt=time.monotonic();info['schedule_shape_references']=learn_shapes(p,info,norm)
            page_timings[p.number]['shape_seconds']=time.monotonic()-pt
            library.extend(info['schedule_shape_references'])
            for t in info['tables']:
                cat='MATERIALS' if t['category'] in ('MATERIAL','MATERIALS','FINISH','FINISHES') else t['category']
                if cat in ('MATERIALS','HARDWARE'):
                    for r in t['rows']:
                        if r.get('label'):known_categories[norm(r['label'])].add(cat)
        stage['shape_learning']=time.monotonic()-tick; tick=time.monotonic()
        print('STAGE drawing extraction',flush=True)
        for p,info in zip(doc,pages):
            if info['page_role']!='DRAWING':info['candidates']=[];info['references']=[];continue
            print(f'DRAWING START {p.number+1}/{len(doc)}',flush=True)
            pt=time.monotonic();info['candidates'],info['references']=extract(p,info,known,nonlabels,library,known_categories)
            page_timings[p.number]['drawing_seconds']=time.monotonic()-pt
            if not library:refine_page(p,info)
            excluded_codes={norm(r['label']) for t in info['tables'] if t['category'] not in SCHEDULE_CATEGORIES for r in t['rows'] if r.get('label')} - known
            info['candidates']=[c for c in info['candidates'] if c['tag'] not in (excluded_codes|external_codes)]
            for r in info['references']:
                ts=targets[(r['target_sheet'],r['target_view'])];r['target_candidates']=ts;r['status']='RESOLVED_CANDIDATE' if len(ts)==1 and r['source_view'] else 'REVIEW_REQUIRED'
                if not ts and r.get('descriptive_reference_evidence') and not any(pg['sheet_id'].upper()==r['target_sheet'].upper() for pg in pages):r['reference_type']='EXTERNAL_DESCRIPTIVE_NOTE'
        for info in pages:
            for category in ('MATERIALS','HARDWARE'):
                info[category]=[c for c in info['candidates'] if c['category']==category]
        counts=Counter(c['status'] for p in pages for c in p['candidates'])
        result=dict(source=str(path),coordinate_system='display PDF points, top-left',routing=dict(method=method,suggested_method=suggested_method,common_candidate_pages=common,local_pages=local,unresolved_local_hints=hints,uncertain=uncertain,provisional=True),known_schedule_labels=sorted(known),schedule_shape_library=library,primary_groups=groups,pages=pages,summary=dict(pages=len(pages),candidates=dict(counts),recovered_grid_tables=sum(p.get('header_grid_tables',0) for p in pages),excluded_general_notes=sum(len(p.get('excluded_general_notes',[])) for p in pages),seconds=round(time.monotonic()-start,3)))
        stage['drawing_extraction']=time.monotonic()-tick; tick=time.monotonic()
        print('STAGE supplement and recovery',flush=True)
        from supplemental_v312 import supplement
        supplement(result,doc)
        from generalization_v313 import supplement_graphics
        supplement_graphics(result,doc)
        result['excluded_pdf_annotation_counts']=annotation_counts
        sanitize(result)
        drawing_learning(result)
        filter_candidates(result)
        recover(result)
        for n,(old,matrix) in orientations.items():
            info=pages[n-1]; info['orientation_normalized']={'original_rotation':old,'analysis_rotation':doc[n-1].rotation}
            restore_coordinates(info,matrix)
            doc[n-1].set_rotation(old)
        stage['supplement_and_recovery']=time.monotonic()-tick
        result['extraction_stage_seconds']=stage
        result['page_timings']=page_timings
        dump(root/'result.json',result)
        if annotate:
            for p,info in zip(doc,pages):
                for c in info['candidates']:
                    r=pdf.Rect(c['shape_bbox'])*p.derotation_matrix
                    color=(.1,.6,.2) if c['category']=='MATERIALS' else (.1,.35,.9)
                    p.draw_rect(r,color=color,width=.8,overlay=True)
            dest=root/'drawing_candidates.pdf'
            if dest.resolve()==path.resolve():raise ValueError('Cannot overwrite source')
            doc.save(dest,garbage=3,deflate=True)
        print(json.dumps({'routing':result['routing'],'summary':result['summary']}),flush=True)
        return result

def main():
    ap=argparse.ArgumentParser();ap.add_argument('input',type=Path);ap.add_argument('--out-dir',type=Path,default=Path('Output/phase2'));ap.add_argument('--annotate',action='store_true');a=ap.parse_args()
    paths=sorted(p for p in a.input.iterdir() if p.suffix.lower()=='.pdf') if a.input.is_dir() else [a.input]
    for p in paths:run(p,a.out_dir,a.annotate)
if __name__=='__main__':main()
