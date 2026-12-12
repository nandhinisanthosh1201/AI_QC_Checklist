"""Phase 1B: ruled-cell and native PDF schedule extraction (prototype).
Coordinates are displayed PDF points, top-left origin. No drawing QC.
Standalone geometry baseline; no AI/OCR inference.
"""
from page_cache import derived, measured
from page_cache import text as cached_text, drawings as cached_drawings, scoped
import argparse, json, re, statistics, importlib.util
from pathlib import Path
from collections import Counter
import pymupdf as pdf

LABELS={'LABEL','CODE','TAG','MARK','ID','ITEM NO.','ITEM #'}
CATEGORIES=r'MATERIALS?|HARDWARE|FINISH(?:ES)?|EQUIPMENT|PLUMBING|ACCESSORIES|APPLIANCES'
HEADING=re.compile(r'^(?:'+CATEGORIES+r')\s+SCHEDULE(?:\s*\([^)]*\))?$',re.I)
INDEX_ID=re.compile(r'[A-Z0-9]+(?:[.-][A-Z0-9]+)*',re.I)
def norm(s): return ' '.join(s.split()).upper()
def box(rect): return [round(v,3) for v in rect]
def union(rects):
    out=pdf.Rect(rects[0])
    for r in rects[1:]: out|=r
    return out

@derived
def page_data(p):
    mat=p.rotation_matrix
    blocks=[(pdf.Rect(b[:4])*mat,[s.strip() for s in b[4].splitlines() if s.strip()]) for b in cached_text(p,'blocks') if b[6]==0]
    words=[(pdf.Rect(w[:4])*mat,w[4]) for w in {(tuple(round(float(x),2) for x in w[:4]),w[4]):w for w in cached_text(p,'words')}.values()]
    return blocks,words

def inside(r,q): return r.contains((q.tl+q.br)*.5)
@measured
def text_in(words,r):
    selected=[(q,t) for q,t in words if inside(r,q)]
    if not selected: return '',None
    # Preserve multiword labels and line order; group by adaptive text height.
    tol=statistics.median(q.height for q,t in selected)*.45
    lines=[]
    for q,t in sorted(selected,key=lambda v:(v[0].y0+v[0].y1)/2):
        y=(q.y0+q.y1)/2
        if not lines or abs(y-lines[-1][0])>tol: lines.append((y,[]))
        lines[-1][1].append((q,t))
    return ' '.join(' '.join(t for q,t in sorted(line,key=lambda v:v[0].x0)) for _,line in lines),box(union([q for q,t in selected]))

def extract_page(p,legacy=None):
    blocks,words=page_data(p); warnings=[]; tables=[]; index=[]; regions=[]
    if not words: return [],[],[],['No native text; OCR/layout fallback required']
    headings=[(r,s[0]) for r,s in blocks if len(s)==1 and HEADING.fullmatch(norm(s[0]))]
    # Table bounds are inferred from the smallest enclosing vector path bounding box,
    # not assumed to be on a particular side of the page.
    paths=[d['rect']*p.rotation_matrix for d in cached_drawings(p,)]
    def enclosing(h,hr):
        candidates=[r for r in paths if r.width>hr.width*.99 and r.height>hr.height*2 and r.contains(h) and r.contains(hr) and r.y0>=h.y0-max(30,h.height*3)]
        return min(candidates,key=lambda r:r.get_area()) if candidates else None
    for h,title in headings:
        candidates=[(r,s) for r,s in blocks if len(s)>=2 and norm(s[0]) in LABELS and r.y0>=h.y1-1 and r.y0-h.y1<max(40,h.height*4) and r.x0<=h.x1 and enclosing(h,r) is not None]
        if not candidates:
            warnings.append('Header unresolved: '+title); continue
        hr,cols=min(candidates,key=lambda v:v[0].y0-h.y1)
        bound=enclosing(h,hr)
        if bound is None:
            warnings.append('Table boundary unresolved: '+title); continue
        # Use header cell coordinates as column anchors. Label cell is not regex-filtered.
        header_words=[(q,t) for q,t in words if inside(hr,q)]
        starts=[]
        for col in cols:
            first=col.split()[0].upper()
            options=[q.x0 for q,t in header_words if t.upper()==first and (not starts or q.x0>starts[-1])]
            if not options: break
            starts.append(min(options))
        if len(starts)!=len(cols):
            warnings.append('Column mapping unresolved: '+title);continue
        edges=[bound.x0]+[x-max(1,hr.height*.12) for x in starts[1:]]+[bound.x1+.5]
        # Native row blocks are independent evidence for the vertical row bounds.
        anchors=[(r,s) for r,s in blocks if r.y0>=hr.y1-1 and inside(bound,r) and abs(r.x0-starts[0])<max(3,hr.height*.5)]
        anchors.sort(key=lambda v:v[0].y0)
        rows=[]
        for j,(r,s) in enumerate(anchors):
            top=hr.y1 if j==0 else (anchors[j-1][0].y1+r.y0)/2
            bottom=bound.y1 if j==len(anchors)-1 else (r.y1+anchors[j+1][0].y0)/2
            if bottom<=top: warnings.append('Overlapping row bands: '+title); continue
            cells={}; cell_boxes={}
            for k,col in enumerate(cols):
                value,bb=text_in(words,pdf.Rect(edges[k],top,edges[k+1],bottom))
                cells[norm(col)]=value;cell_boxes[norm(col)]=bb
            label=cells[norm(cols[0])]
            if not label: warnings.append('Empty label row: '+title);continue
            description=cells.get('DESCRIPTION',''); typ=cells.get('TYPE','')
            scope='BY_OTHERS' if 'BY OTHERS' in norm(title) else ('PARTIAL_OR_UNCERTAIN' if 'BY OTHERS' in norm(typ+' '+description) else 'UNSPECIFIED')
            # Retain verbatim evidence, do not infer component exclusions from partial notes.
            rows.append(dict(label=label,category=title.split()[0].upper(),type=typ,description=description,cells=cells,cell_bboxes=cell_boxes,label_bbox=cell_boxes[norm(cols[0])],scope=scope,applicability_evidence=[m.group(0) for m in re.finditer(r'ONLY USED IN BUILDING\s+\w+',description,re.I)],nonlabel_code_candidates=sorted(set(re.findall(r'\b[A-Z0-9]+(?:[-.][A-Z0-9]+)+\b',typ+' '+description,re.I))),source_block=s,status='REVIEW' if any(not v for v in cells.values()) else 'EXTRACTED'))
        if not rows: warnings.append('No rows extracted: '+title)
        tables.append(dict(title=title,category=title.split()[0].upper(),bbox=box(bound),columns=cols,rows=rows,method='native_cell_geometry',status='EXTRACTED' if rows else 'REVIEW'))
        regions.append(dict(kind='schedule',title=title,bbox=box(bound)))
    # Index blocks, including continuation columns without repeated header.
    for r,s in blocks:
        if len(s)<3 or not INDEX_ID.fullmatch(s[0]) or not re.fullmatch(r'[A-Z]*\d+\.\d+',s[1],re.I): continue
        if not re.search(r'[A-Za-z]',s[2]):continue
        if any(inside(pdf.Rect(t['bbox']),r) for t in tables):continue
        index.append(dict(module=s[0],sheet=s[1],description=' '.join(s[2:]),bbox=box(r)))
    # Require actual index header before trusting index-like rows.
    if not any(len(s)>=3 and re.fullmatch(r'MODULE\s*#?',s[0],re.I) and re.fullmatch(r'SHEET\s*#?',s[1],re.I) for r,s in blocks): index=[]
    if index:
        groups=[]
        for item in sorted(index,key=lambda x:x['bbox'][0]):
            if not groups or abs(groups[-1][0]['bbox'][0]-item['bbox'][0])>10:groups.append([])
            groups[-1].append(item)
        for group in groups: regions.append(dict(kind='drawing_index',bbox=box(union([pdf.Rect(x['bbox']) for x in group]))))
    # Optional existing compact-table parser: explicitly a lower-confidence adapter.
    if not tables and not headings and legacy and any(re.search(r'^\s*(MATERIALS?|HARDWARE)\s*$',line,re.I) for r,s in blocks for line in s):
        try:
            data=legacy.extract_table_data_from_page(p)
            if data:
                sections,x0,x1,ys,*_=data
                for sec in sections:
                    rows=[]
                    for row in sec['rows']:
                        matches=[q for q,t in words if norm(t)==norm(row['code']) and x0<=q.x0<x1 and min(ys)<=q.y0<=max(ys)]
                        rows.append(dict(label=row['code'],description=row.get('description',''),quantity=row.get('qty',''),shape=row.get('shape'),label_bbox=box(matches[0]) if len(matches)==1 else None,status='REVIEW',raw_cells=row.get('raw_cells',[])))
                    tables.append(dict(title=sec['section_header'],category=sec['section_header'],bbox=[x0,min(ys),x1,max(ys)],method='legacy_compact_adapter',status='REVIEW',rows=rows))
                regions.append(dict(kind='legacy_table',bbox=[x0,min(ys),x1,max(ys)]))
        except Exception as e: warnings.append('Legacy adapter: '+str(e))
    if not tables and not headings and any(re.search(r'\b(MATERIALS?|HARDWARE)\b',line,re.I) and len(line.split())<=3 for r,s in blocks for line in s): warnings.append('Possible compact schedule; inspect or use legacy adapter')
    return tables,index,regions,warnings

# Phase 1B: reconstruct ruled tables before using the original text-alignment route.
GRID_HEADING=re.compile(r'^(?:'+CATEGORIES+r')(?:\s+SCHEDULE)?(?:\s*\([^)]*\))?$|^WOOD\s*&\s*FINISHING\s+SPECIFICATIONS$',re.I)
@measured
def ruled_tables(p,blocks,words):
    from collections import defaultdict
    H=defaultdict(set); V=[]
    def line(a,b):
        a=a*p.rotation_matrix;b=b*p.rotation_matrix
        if abs(a.y-b.y)<.3 and abs(a.x-b.x)>10:
            H[(round(min(a.x,b.x),1),round(max(a.x,b.x),1))].add(round((a.y+b.y)/2,1))
        elif abs(a.x-b.x)<.3:
            V.append((round((a.x+b.x)/2,1),min(a.y,b.y),max(a.y,b.y)))
    for d in cached_drawings(p,):
        if d.get('type')=='f': continue
        for it in d['items']:
            if it[0]=='l': line(it[1],it[2])
            elif it[0] in ('re','qu'):
                r=it[1]; pts=[r.tl,r.tr,r.br,r.bl,r.tl] if it[0]=='re' else [r.ul,r.ur,r.lr,r.ll,r.ul]
                for a,b in zip(pts,pts[1:]):line(a,b)
    heads=[(pdf.Rect(l['bbox'])*p.rotation_matrix, text) for b in cached_text(p,'dict',flags=pdf.TEXTFLAGS_TEXT)['blocks'] if 'lines' in b for l in b['lines'] for text in [''.join(span['text'] for span in l['spans']).strip()] if GRID_HEADING.fullmatch(norm(text))]
    results=[];warnings=[]
    for h,title in heads:
        center=(h.tl+h.br)*.5
        choices=[]
        for (x0,x1),ys in H.items():
            ys=sorted(ys)
            if x0>h.x0+1 or x1<h.x1-1 or len(ys)<3:continue
            for j,(a,b) in enumerate(zip(ys,ys[1:])):
                if a<=center.y<=b and b-a<=max(h.height*2.5,25):choices.append((x1-x0,x0,x1,ys,j))
        if not choices:continue
        _,x0,x1,ys,j=min(choices,key=lambda q:q[0])
        # Follow contiguous horizontal bands; stop at a new heading or large gap.
        bands=[]
        typical=statistics.median([b-a for a,b in zip(ys,ys[1:]) if b-a>1])
        for a,b in zip(ys[j+1:],ys[j+2:]):
            if b-a>max(typical*3, h.height*4):break
            r=pdf.Rect(x0,a,x1,b)
            if not norm(title).startswith('WOOD &') and any(inside(r,hh) and hh!=h and norm(tt) not in ('MATERIAL','MATERIALS') for hh,tt in heads):break
            # Column lines must cross the full row, excluding internal tag-symbol edges.
            edges=sorted({x0,x1}|{x for x,y0,y1 in V if x0+1<x<x1-1 and y0<=a+.6 and y1>=b-.6})
            if len(edges)<3:break
            cells=[text_in(words,pdf.Rect(l,a,rgt,b)) for l,rgt in zip(edges,edges[1:])]
            bands.append((a,b,edges,cells))
        if not bands:continue
        # Wood table: the full-width bands include a two-level header. Recover leaf columns
        # from the data band and join parent and child header text separately.
        wood=norm(title).startswith('WOOD &')
        if wood:
            data=[v for v in bands if v[3][0][0] and re.fullmatch(r'[A-Z0-9]+(?:[-.][A-Z0-9]+)+',v[3][0][0],re.I)]
            if not data:continue
            edges=data[0][2]; top=bands[0][0]; bottom=data[0][0]
            # Find partial horizontal header dividers and use spanning cells as parents.
            dividers=[(y,l,r) for (l,r),yy in H.items() for y in yy if top+1<y<bottom-1 and l>=x0-1 and r<=x1+1]
            split=max((y for y,l,r in dividers),default=top)
            parent_edges=sorted({x0,x1}|{x for x,y0,y1 in V if x0+1<x<x1-1 and y0<=top+.6 and y1>=split-.6})
            cols=[]
            for l,rgt in zip(edges,edges[1:]):
                parent=next(((a,b) for a,b in zip(parent_edges,parent_edges[1:]) if a<=l+.6 and b>=rgt-.6),None)
                if parent and parent[1]-parent[0]>rgt-l+1 and split>top:
                    prefix=text_in(words,pdf.Rect(parent[0],top,parent[1],split))[0]
                    leaf=text_in(words,pdf.Rect(l,split,rgt,bottom))[0]
                    name=' / '.join(v for v in (prefix,leaf) if v)
                else:name=text_in(words,pdf.Rect(l,top,rgt,bottom))[0]
                cols.append(norm(name) or 'UNRESOLVED_COLUMN_'+str(len(cols)+1))
            if len(set(cols))!=len(cols):warnings.append('Ambiguous hierarchical headers: '+title);continue
            bands=data
        else:
            first=[norm(v[0]) for v in bands[0][3]]
            if first[0] in LABELS:
                cols=first;bands=bands[1:]
            elif len(first)==2 and re.fullmatch(r'[A-Z0-9]+(?:[-. ][A-Z0-9]+)+',first[0]):cols=['TAG','DESCRIPTION']
            else:continue
        rows=[]
        for a,b,edges,values in bands:
            if len(values)!=len(cols): warnings.append('Inconsistent ruled columns: '+title);break
            label=values[0][0]
            if not label:break
            cells=dict(zip(cols,[v[0] for v in values]));bbs=dict(zip(cols,[v[1] for v in values]));desc=cells.get('DESCRIPTION','');typ=cells.get('TYPE','')
            evidence=' '.join(cells.values())
            rows.append(dict(label=label,category='WOOD_FINISHING_SPECIFICATIONS' if wood else ('MATERIAL' if title.split()[0].upper()=='MATERIALS' else title.split()[0].upper()),type=typ,description=desc,cells=cells,cell_bboxes=bbs,label_bbox=values[0][1],scope='BY_OTHERS' if 'BY OTHERS' in norm(title) else 'PARTIAL_OR_UNCERTAIN' if 'BY OTHERS' in norm(evidence) else 'UNSPECIFIED',applicability_evidence=[m.group(0) for m in re.finditer(r'ONLY USED IN BUILDING\s+\w+|MRI ROOM ONLY|FOR PULLOUTS TRASH ONLY',desc,re.I)],nonlabel_code_candidates=sorted(set(re.findall(r'\b[A-Z0-9]+(?:[-.][A-Z0-9]+)+\b',typ+' '+desc,re.I))),status='EXTRACTED' if all(cells.values()) else 'REVIEW'))
        if rows:
            results.append(dict(title=title,category=rows[0]['category'],bbox=box(pdf.Rect(x0,ys[j],x1,bands[len(rows)-1][1])),columns=cols,rows=rows,method='ruled_cell_geometry',status='EXTRACTED' if all(r['status']=='EXTRACTED' for r in rows) else 'REVIEW'))
    return results,warnings

_native_extract_page=extract_page
def extract_page(p,legacy=None):
    tables,index,regions,warnings=_native_extract_page(p,None)
    blocks,words=page_data(p)
    ruled,issues=ruled_tables(p,blocks,words)
    for t in ruled:
        # Prefer complete native borderless extraction if the ruled route is shorter.
        matches=[a for a in tables if norm(a['title'])==norm(t['title']) and pdf.Rect(a['bbox']).intersects(pdf.Rect(t['bbox']))]
        if matches and max(len(a['rows']) for a in matches)>len(t['rows']):continue
        for a in matches:tables.remove(a)
        regions=[r for r in regions if not (r['kind']=='schedule' and any(r['bbox']==a['bbox'] for a in matches))]
        tables.append(t);regions.append(dict(kind='schedule',title=t['title'],bbox=t['bbox']))
    warnings=[w for w in warnings if not any(w.endswith(': '+t['title']) for t in ruled) and not (ruled and w.startswith('Possible compact schedule'))]+issues
    return tables,index,regions,warnings

def run(path,out,legacy=None,annotate=False):
    result={'source':str(path),'coordinate_system':'display PDF points, top-left','pages':[]}
    with pdf.open(path) as doc:
        for p in doc:
            tables,index,regions,warnings=extract_page(p,legacy)
            entry=dict(page=p.number+1,rotation=p.rotation,tables=tables,index=index,regions=regions,warnings=warnings)
            result['pages'].append(entry)
            for t in tables:
                print(f"Page {p.number+1} | {t['title']} | {len(t['rows'])} rows | {t['method']}")
                for row in t['rows']: print('  '+(' | '.join(k+': '+v for k,v in row['cells'].items()) if t['category']=='WOOD_FINISHING_SPECIFICATIONS' else row['label']+' | '+row.get('type','')+' | '+row.get('description','')))
            if index: print(f'  Drawing index: {len(index)} rows')
            for warning in warnings: print('  REVIEW: '+warning)
            if annotate:
                for r in regions:
                    p.draw_rect(pdf.Rect(r['bbox'])*p.derotation_matrix,color=(0,.45,.85) if r['kind']=='drawing_index' else (0,.65,.2),width=2,overlay=True)
        result['summary']=dict(pages=len(doc),tables=sum(len(p['tables']) for p in result['pages']),rows=sum(len(t['rows']) for p in result['pages'] for t in p['tables']),index_rows=sum(len(p['index']) for p in result['pages']),warnings=sum(len(p['warnings']) for p in result['pages']))
        allindex=[r for p in result['pages'] for r in p['index']];result['duplicate_index_sheets']={k:v for k,v in Counter(r['sheet'] for r in allindex).items() if v>1}
        out.mkdir(parents=True,exist_ok=True)
        dest=out/(path.stem+'.json');dest.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
        if annotate:
            target=out/(path.stem+'_layout.pdf')
            if target.resolve()==path.resolve(): raise ValueError('Cannot overwrite input')
            doc.save(target,garbage=3,deflate=True)
        print(json.dumps(result['summary'])); print('JSON:',dest)
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('input',nargs='+',type=Path);parser.add_argument('--out-dir',type=Path,default=Path('phase1_output'));parser.add_argument('--annotate',action='store_true');a=parser.parse_args()
    legacy=None
    files=[]
    for p in a.input: files.extend(sorted(p.rglob('*.pdf')) if p.is_dir() else [p])
    if not files:parser.error('No PDFs found')
    if len({p.stem.lower() for p in files})!=len(files):parser.error('Duplicate PDF basenames; run separately to prevent overwrite')
    for p in files:run(p,a.out_dir,legacy,a.annotate)
if __name__=='__main__':main()
