"""Standalone V18 drawing locator integrating V16, V17 and Phase 2.

Usage: python sheet_understanding_v18.py input.pdf [drawing] --page 1 --out output
Dependencies: pip install pymupdf pillow numpy opencv-python
Optional DINO: pip install torch transformers; model downloads on first use.

Coordinates for region analysis are DISPLAY (rotated page) PDF points.
Crop boxes are transformed back to UNROTATED PDF points.
All outputs are proposals; no boundary is asserted ground-truth accurate.
"""
from __future__ import annotations
import argparse, json, re, math
from pathlib import Path
from dataclasses import dataclass
import pymupdf as fitz
import statistics
from PIL import Image, ImageDraw

@dataclass
class Caption:
    number: str
    title: str
    bbox: fitz.Rect
    direction: tuple
    def to_json(self):
        return dict(number=self.number,title=self.title,bbox_pt=list(self.bbox),direction=list(self.direction))

def parse_target(s):
    m=re.fullmatch(r'\s*([\w.\-]+)\s*/\s*([\w.\-]+)\s*',s)
    if not m: raise ValueError('Expected DRAWING/SHEET, e.g. 1C/A6.03')
    return m.group(1).upper(),m.group(2).upper()

def rect_center(r):return ((r.x0+r.x1)/2,(r.y0+r.y1)/2)
def clamp(r, bounds):return r & bounds

def _norm_sheet(s):
    return re.sub(r"[^A-Z0-9]", "", str(s).upper())


def find_sheet(doc, sheet):
    """Identify a sheet number from native text, preferring title-block placement.

    Unlike drawing caption numbers, sheet numbers can be decimal (e.g. 1.3).
    """
    candidates = []
    for i, page in enumerate(doc):
        for w in page.get_text("words"):
            token = w[4].strip(" :;,\t\n")
            if _norm_sheet(token) != _norm_sheet(sheet):
                continue
            box = fitz.Rect(w[:4]) * page.rotation_matrix
            cx, cy = rect_center(box)
            # The same token can occur as a callout; title-block location matters.
            score = (4 if cx > page.rect.width * .82 else 0) + (3 if cy > page.rect.height * .78 else 0)
            score += 1 if len(token) == len(sheet) else 0
            candidates.append((score, i, list(box)))
    if not candidates:
        raise ValueError(f"Sheet {sheet} not found in native PDF text; inspect title block or use OCR fallback")
    high = max(v[0] for v in candidates)
    winners = sorted(set(v[1] for v in candidates if v[0] == high))
    if len(winners) != 1:
        raise ValueError(f"Sheet {sheet} ambiguous across pages {[i+1 for i in winners]}")
    return winners[0]


def extract_caption_candidates(page):
    """Find inline and detached view-number captions, not numeric title-block tags.

    Example supported detached layout:
       (circled 1)  ELEVATION EAST- MEN'S RR 209
    """
    mat = page.rotation_matrix
    lines = []
    for block in page.get_text("dict")["blocks"]:
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            content = " ".join(t["text"].strip() for t in line["spans"] if t["text"].strip())
            content = re.sub(r"\s+", " ", content).strip()
            if not content:
                continue
            x, y = line.get("dir", (1, 0))
            direction = (x * mat.a + y * mat.c, x * mat.b + y * mat.d)
            lines.append((content, fitz.Rect(line["bbox"]) * mat, direction))
    found = []
    for content, box, direction in lines:
        m = re.match(r"^((?:[0-9]{1,3}(?:[.\-_][A-Z0-9]{1,3})*[A-Z]{0,2}|[A-Z][0-9]{0,2}(?:[.\-_][A-Z0-9]{1,3})*))\s+(.{5,110})$", content, re.I)
        if m and re.search(r"[A-Z]{3}", m.group(2), re.I):
            found.append(Caption(m.group(1).upper(), m.group(2), box, direction))
    # Match separately printed view number at the leading edge of a title line.
    # Restrict to long textual lines; exclude table rows and title-block fields.
    for content, title_box, direction in lines:
        if not (len(content) >= 7 and re.search(r"[A-Z]{3}", content, re.I)):
            continue
        # Exclude annotation lines BEFORE detached-number matching. Otherwise
        # a number can bind to its SCALE line instead of the actual view title.
        if re.match(r"^(?:SCALE\b|ARCH\s*REF\b|REFER\s+TO\b|NTS\b|SHEET\b)", content, re.I):
            continue
        if re.match(r"^(?:[0-9]{1,3}(?:[.\-_][A-Z0-9]{1,3})*[A-Z]{0,2}|[A-Z][0-9]{0,2}(?:[.\-_][A-Z0-9]{1,3})*)\s+", content, re.I):
            continue
        if abs(direction[0]) < .75:
            continue
        matches = []
        for number, num_box, ndir in lines:
            if not re.fullmatch(r"(?:[0-9]{1,3}(?:[.\-_][A-Z0-9]{1,3})*[A-Z]{0,2}|[A-Z][0-9]{0,2}(?:[.\-_][A-Z0-9]{1,3})*)", number, re.I):
                continue
            if abs(ndir[0] - direction[0]) > .35 or abs(ndir[1] - direction[1]) > .35:
                continue
            # Number immediately to the left, approximately same baseline.
            gap = title_box.x0 - num_box.x1
            dy = abs(rect_center(title_box)[1] - rect_center(num_box)[1])
            if -2 <= gap <= max(35, 3.2 * title_box.height) and dy <= max(15, 1.4 * title_box.height):
                matches.append((max(0, gap) + dy, number, num_box))
        if matches:
            _, number, num_box = min(matches)
            merged = fitz.Rect(min(num_box.x0, title_box.x0), min(num_box.y0, title_box.y0),
                               max(num_box.x1, title_box.x1), max(num_box.y1, title_box.y1))
            found.append(Caption(number.upper(), content, merged, direction))
    dedup = {}
    for c in found:
        key = (c.number, round(c.bbox.y0 / 5), round(c.bbox.x0 / 10))
        if key not in dedup or len(c.title) > len(dedup[key].title):
            dedup[key] = c
    # A scale line is not a drawing title even if a detached number sits beside it.
    # Exclude other annotation-like lines before layout analysis.
    return [c for c in dedup.values() if not re.match(
        r"^(?:SCALE\b|ARCH\s*REF\b|REFER\s+TO\b|NTS\b|SHEET\b)",
        c.title.strip(), re.I)]


def group_rows(caps, target):
    """Group by baseline coordinate in DISPLAY space, not raw PDF space."""
    # Ignore captions with unrelated text orientation when finding neighbors.
    same=[c for c in caps if abs(c.direction[0]-target.direction[0])<.3 and abs(c.direction[1]-target.direction[1])<.3]
    horizontal=abs(target.direction[0])>=abs(target.direction[1])
    if not horizontal:raise ValueError('Non-horizontal displayed caption: review required; cannot safely infer view cell')
    rows=[]
    for c in sorted(same,key=lambda c:rect_center(c.bbox)[1]):
        cy=rect_center(c.bbox)[1]
        tol=max(13,1.6*c.bbox.height)
        if not rows or abs(cy-sum(rect_center(z.bbox)[1] for z in rows[-1])/len(rows[-1]))>tol:
            rows.append([c])
        else:rows[-1].append(c)
    for r in rows:r.sort(key=lambda c:rect_center(c.bbox)[0])
    return rows

def region_proposals(page, caps, target):
    """Caption-leading-edge cells; overlapping columns define vertical predecessors.

    A tall plan can coexist with several short elevation rows to its right.
    Thus a previous caption row is NOT a top boundary unless its view column
    horizontally overlaps the target column.
    """
    rows = group_rows(caps, target)
    ri = next(i for i, row in enumerate(rows) if target in row)
    row = rows[ri]
    ci = row.index(target)
    bounds = page.rect
    cap = target.bbox
    margin = max(6.0, cap.height * .40)
    x0 = max(bounds.x0 + bounds.width*.012, cap.x0 - margin)
    if ci + 1 < len(row):
        x1 = row[ci+1].bbox.x0 - margin
    else:
        x1 = bounds.x1 - bounds.width*.012
    # Structural vertical separators may constrain the right edge.
    verticals = []
    horizontals = []
    for d in page.get_drawings():
        for it in d['items']:
            if it[0] != 'l': continue
            a = it[1] * page.rotation_matrix
            b = it[2] * page.rotation_matrix
            if abs(a.x-b.x) < 2 and abs(a.y-b.y) > bounds.height*.13:
                verticals.append((a.x+b.x)/2)
            if abs(a.y-b.y) < 2 and abs(a.x-b.x) > bounds.width*.15:
                horizontals.append(((a.y+b.y)/2, min(a.x,b.x), max(a.x,b.x)))
    # Use only a separator close to the inferred right side, not interior walls.
    near = [x for x in verticals if cap.x1 + margin < x < x1 + margin
            and x >= cap.x0 + max(cap.width*.55, (x1-x0)*.65)]
    if near: x1 = min(x1, min(near)-2)
    if x1 <= x0 + 35: raise ValueError('Cannot establish target column')
    # Only captions whose inferred columns overlap ours can constrain y0.
    predecessors = []
    for previous in rows[:ri]:
        for j, other in enumerate(previous):
            ox0 = other.bbox.x0 - margin
            ox1 = (previous[j+1].bbox.x0 - margin if j+1 < len(previous)
                   else bounds.x1 - bounds.width*.012)
            overlap = max(0, min(x1, ox1)-max(x0, ox0))
            if overlap > .20 * min(x1-x0, ox1-ox0):
                predecessors.append(other.bbox.y1)
    y0 = max(predecessors)+max(4, cap.height*.2) if predecessors else bounds.y0+max(6,bounds.height*.008)
    y1 = cap.y0 - max(1.0, cap.height*.04)
    base = (fitz.Rect(x0,y0,x1,y1) & bounds)
    if base.is_empty or base.width < 35 or base.height < 35:
        raise ValueError('Invalid target geometry cell; inspect caption diagnostics')
    # Geometry-only envelope, retaining extreme vector coordinates. This is
    # a proposal, never a guarantee of the exact annotated view boundary.
    rects = []
    for d in page.get_drawings():
        for it in d['items']:
            if it[0] == 'l':
                a = it[1]*page.rotation_matrix; b = it[2]*page.rotation_matrix
                r = fitz.Rect(min(a.x,b.x),min(a.y,b.y),max(a.x,b.x),max(a.y,b.y))
            elif it[0] == 're':
                r = fitz.Rect(it[1])*page.rotation_matrix
            else: continue
            r = r & base
            if r.is_empty: continue
            if r.width >= base.width*.94 or r.height >= base.height*.94: continue
            if r.width < 1 and r.height < 1: continue
            rects.append(r)
    geom = None
    if len(rects) >= 8:
        xs = sorted([v for r in rects for v in (r.x0,r.x1)])
        ys = sorted([v for r in rects for v in (r.y0,r.y1)])
        def q(vals,p): return vals[int((len(vals)-1)*p)]
        candidate = fitz.Rect(max(base.x0,q(xs,.005)-6),max(base.y0,q(ys,.005)-6),
                              min(base.x1,q(xs,.995)+6),min(base.y1,q(ys,.995)+6)) & base
        if candidate.width > base.width*.3 and candidate.height > base.height*.3:
            geom = candidate
    proposals = [('caption_cell',base)]
    if geom: proposals.append(('vector_envelope',geom))
    return proposals, dict(row_index=ri, rows=len(rows),
                           same_row_neighbors=[c.number for c in row if c is not target],
                           predecessor_count=len(predecessors),vector_segments=len(rects),
                           layout_method='caption_leading_edges_column_overlap')


def candidate_completeness(candidate, geometry, cell):
    """Compare DINO proposal against a vector-supported region."""
    if geometry is None: return None
    intersection = (candidate & geometry).get_area()
    return intersection/max(1.0, geometry.get_area())

def run_dino(page, roi, dpi, floor):
    """Self-contained Grounding DINO inference (no local Python imports)."""
    try:
        import torch
        from transformers import AutoProcessor, AutoModelForZeroShotObjectDetection
    except ImportError as exc:
        raise RuntimeError("DINO requires: pip install torch transformers") from exc

    model_id = "IDEA-Research/grounding-dino-base"
    prompt = ("architectural interior elevation drawing . architectural elevation . "
              "floor plan . architectural section . architectural detail drawing .")
    scale = dpi / 72.0
    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=roi, alpha=False)
    im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"[DINO] Loading {model_id} on {device}")
    processor = AutoProcessor.from_pretrained(model_id)
    model = AutoModelForZeroShotObjectDetection.from_pretrained(model_id).to(device).eval()
    inputs = processor(images=im, text=prompt, return_tensors="pt")
    inputs = {k: v.to(device) if hasattr(v, "to") else v for k, v in inputs.items()}
    with torch.inference_mode():
        outputs = model(**inputs)
    try:
        processed = processor.post_process_grounded_object_detection(
            outputs, inputs["input_ids"], threshold=floor,
            text_threshold=0.10, target_sizes=[(im.height, im.width)])[0]
    except TypeError:
        processed = processor.post_process_grounded_object_detection(
            outputs, inputs["input_ids"], box_threshold=floor,
            text_threshold=0.10, target_sizes=[(im.height, im.width)])[0]
    result = []
    for box, score in zip(processed["boxes"], processed["scores"]):
        x0, y0, x1, y1 = [float(v) for v in box.tolist()]
        r = fitz.Rect(roi.x0 + x0/scale, roi.y0 + y0/scale,
                      roi.x0 + x1/scale, roi.y0 + y1/scale)
        if not r.is_empty:
            result.append(dict(bbox=r, score=float(score)))
    return result

def _intersection_fraction(a, b):
    return (a & b).get_area() / max(1.0, a.get_area())


def rank_dino(detections, cell, caption, other_caps, min_score=0.0):
    """Conservative target-specific ranking; do not reward large boxes alone.

    In the conventional horizontal-caption case the view is above the caption.
    Candidates crossing the caption baseline or a neighbor's caption are rejected.
    """
    out = []
    cap_cx, _ = rect_center(caption.bbox)
    cap_h = max(1.0, caption.bbox.height)
    for d in detections:
        raw = d['bbox']
        if _intersection_fraction(raw, cell) < .96:
            continue
        b = raw & cell
        if b.is_empty or b.width < 12 or b.height < 12:
            continue
        area = b.get_area() / max(1.0, cell.get_area())
        if not .045 <= area <= .92:
            continue
        # Captions conventionally sit below the view. The bounding box must
        # not extend substantially below the target caption's top edge.
        below_caption = max(0.0, b.y1 - caption.bbox.y0)
        if below_caption > max(6.0, .65 * cap_h):
            continue
        if b.y0 >= caption.bbox.y0:
            continue
        # Exclude other captions and reject detections spanning adjacent views.
        if any(_intersection_fraction(c.bbox, b) > .08 for c in other_caps):
            continue
        # A target caption normally starts near the left of its drawing,
        # not necessarily at the drawing's horizontal center.
        horizontal_gap = max(b.x0 - cap_cx, cap_cx - b.x1, 0.0)
        if horizontal_gap > max(20.0, .14 * cell.width):
            continue
        # Prevent the pathological tall, thin strips seen in prior overlays.
        aspect = b.width / max(1.0, b.height)
        if aspect < .42 and cell.width > cell.height * .8:
            continue
        gap = max(0.0, caption.bbox.y0 - b.y1)
        if gap > max(35.0, .28 * cell.height):
            continue
        # Avoid rewarding huge detections: preference is a plausible geometry
        # envelope, not the largest region inside the cell.
        coverage = min(1.0, area / .38)
        score = (.56 * d['score'] + .17 * coverage
                 + .15 * (1.0 - min(1.0, horizontal_gap / max(1.0, cell.width)))
                 + .12 * (1.0 - min(1.0, gap / max(1.0, cell.height))))
        if score >= min_score:
            out.append((score, dict(d, bbox=b, raw_bbox=raw)))
    out.sort(key=lambda x: x[0], reverse=True)
    return out


def separate_geometry_and_export(candidate, caption, cell, include_caption=False):
    """Do not conflate drawing geometry with title/caption strip."""
    geom = candidate & cell
    # Hard-stop at the caption top: never extend into the next drawing row.
    geom = fitz.Rect(geom.x0, geom.y0, geom.x1,
                     min(geom.y1, caption.bbox.y0 - 1.0))
    if geom.is_empty or geom.height < 12:
        raise ValueError('Candidate does not contain usable geometry above caption')
    if not include_caption:
        return geom, geom
    margin = max(3.0, caption.bbox.height * .25)
    export_box = fitz.Rect(min(geom.x0, caption.bbox.x0 - margin), geom.y0,
                           max(geom.x1, caption.bbox.x1 + margin),
                           caption.bbox.y1 + margin) & cell
    return geom, export_box

def export(pdf_path,target,out_dir,use_dino=False,dpi=130,floor=.08,include_caption=False,page_number=None):
    drawing,sheet=parse_target(target)
    out=Path(out_dir);out.mkdir(parents=True,exist_ok=True)
    with fitz.open(pdf_path) as doc:
        if page_number is not None:
            idx = page_number - 1
            if idx < 0 or idx >= len(doc):
                raise ValueError(f"Page {page_number} out of range; PDF has {len(doc)} pages")
        else:
            if sheet == 'UNKNOWN':
                raise ValueError("Provide --page N or a real sheet identifier with --sheet")
            idx = find_sheet(doc, sheet)
        page=doc[idx]
        caps=extract_captions(page)
        (out/'caption_diagnostics.json').write_text(json.dumps([c.to_json() for c in caps],indent=2))
        matches=[c for c in caps if c.number==drawing]
        if len(matches)!=1:raise ValueError(f'Expected one caption for {target}; found {len(matches)}; see caption_diagnostics.json')
        cap=matches[0]
        proposals,layout=region_proposals(page,caps,cap)
        cell=proposals[0][1]
        dets=run_dino(page,cell,dpi,floor) if use_dino else []
        ranked=rank_dino(dets,cell,cap,[c for c in caps if c is not cap])
        selected=ranked[0][1]['bbox'] if ranked else None
        vector_box = next((r for n,r in proposals if n=='vector_envelope'), None)
        completeness = candidate_completeness(selected,vector_box,cell) if selected else None
        # Reject visibly partial DINO boxes. A broad vector proposal is safer
        # for review than a confidently incomplete drawing crop.
        partial_dino = completeness is not None and completeness < .72
        if partial_dino: selected = None
        if selected is not None:
            geometry_box, box = separate_geometry_and_export(selected,cap,cell,include_caption)
        else:
            # The cell is only a search ROI, never a verified boundary.
            geometry_box, box = None, (vector_box if vector_box is not None else cell)
        # The vector envelope is a diagnostic proposal only: quantiles can trim
        # legitimate annotation/geometry. Prefer the safe cell until validated.
        # All output coordinates are DISPLAY PDF points; cropbox requires unrotated.
        unrotated=box*page.derotation_matrix
        result=dict(target=f'{drawing}/{sheet}',page_number=idx+1,title=cap.title,
                    page_rotation=page.rotation,caption_bbox_pt=list(cap.bbox),
                    search_roi_pt=list(cell),roi_proposals=[dict(name=n,bbox_pt=list(r)) for n,r in proposals],
                    bbox_pt=list(box),bbox_unrotated_pt=list(unrotated),
                    geometry_bbox_pt=list(geometry_box) if geometry_box else None,
                    include_caption=include_caption,
                    status='DINO_CANDIDATE_REVIEW_REQUIRED' if selected is not None else 'GEOMETRY_PROPOSAL_REVIEW_REQUIRED',
                    boundary_source='dino_candidate' if selected is not None else ('vector_envelope_fallback' if vector_box is not None else 'search_cell_fallback'),
                    dino_vector_coverage=completeness,partial_dino_rejected=bool(partial_dino),
                    dino_candidate_count=len(dets),layout=layout)
        (out/'result.json').write_text(json.dumps(result,indent=2))
        scale=min(1.6,2300/max(page.rect.width,page.rect.height))
        pix=page.get_pixmap(matrix=fitz.Matrix(scale,scale),alpha=False)
        image=Image.frombytes('RGB',(pix.width,pix.height),pix.samples)
        draw=ImageDraw.Draw(image)
        def rectangle(r,color,width):draw.rectangle([round(v*scale) for v in r],outline=color,width=width)
        rectangle(cell,'#E69F00',4)
        for n,r in proposals[1:]:rectangle(r,'#06A6B1',3)
        rectangle(cap.bbox,'#0B65D8',5)
        if selected is not None:rectangle(geometry_box,'#18A05A',6)
        image.save(out/'overlay.png')
        crop=fitz.open();crop.insert_pdf(doc,from_page=idx,to_page=idx)
        crop[0].set_cropbox(unrotated + (page.cropbox.x0, page.cropbox.y0, page.cropbox.x0, page.cropbox.y0))
        crop.save(out/'target_crop.pdf',garbage=4,deflate=True);crop.close()
        return result



# V8: explicit caption graph and geometry-aware region hypotheses.
# A graph is a spatial relationship model, not a learned semantic scene graph.
def _rect_list(r):
    return [float(v) for v in r]


def build_layout_graph(page, captions):
    """Return view nodes, directional edges, and long vector separators."""
    nodes = []
    for i, c in enumerate(captions):
        nodes.append(dict(id=i, number=c.number, title=c.title,
                          caption_bbox_pt=_rect_list(c.bbox), direction=list(c.direction)))
    edges = []
    for i, a in enumerate(captions):
        ax, ay = rect_center(a.bbox)
        for j, b in enumerate(captions):
            if i == j: continue
            bx, by = rect_center(b.bbox)
            dx, dy = bx-ax, by-ay
            if abs(dx) < max(18, a.bbox.width*.25) and abs(dy)>5:
                rel = 'below' if dy>0 else 'above'
                distance = abs(dy)
            elif abs(dy) < max(18, a.bbox.height*2.0) and abs(dx)>5:
                rel = 'right' if dx>0 else 'left'
                distance = abs(dx)
            else:
                continue
            edges.append(dict(source=i, target=j, relation=rel, distance_pt=round(distance,2)))
    separators=[]
    for drawing in page.get_drawings():
        for item in drawing['items']:
            if item[0]!='l': continue
            a=item[1]*page.rotation_matrix
            b=item[2]*page.rotation_matrix
            dx,dy=abs(a.x-b.x),abs(a.y-b.y)
            if dx>page.rect.width*.24 and dy<2.5:
                separators.append(dict(orientation='horizontal', position=(a.y+b.y)/2,
                                       start=min(a.x,b.x),end=max(a.x,b.x)))
            elif dy>page.rect.height*.22 and dx<2.5:
                separators.append(dict(orientation='vertical', position=(a.x+b.x)/2,
                                       start=min(a.y,b.y),end=max(a.y,b.y)))
    # Deduplicate long separator segments with near-identical coordinates.
    unique={}
    for s in separators:
        key=(s['orientation'],round(s['position']/2),round(s['start']/8),round(s['end']/8))
        unique[key]=s
    return dict(nodes=nodes,edges=edges,separators=list(unique.values()))


def _clip_to_sheet_content(page, caption, cell, graph):
    """Find a plausible information-column divider, without assuming right 14%."""
    cx,cy=rect_center(caption.bbox)
    candidates=[]
    for s in graph['separators']:
        if s['orientation']!='vertical':continue
        x=s['position']
        if x <= max(cx+caption.bbox.height*3,cell.x0+cell.width*.25):continue
        # Long separator extending across substantial fraction of drawing height.
        overlap=max(0,min(s['end'],cell.y1)-max(s['start'],cell.y0))
        if overlap >= cell.height*.42:
            candidates.append(x)
    if candidates:
        right=min(cell.x1,min(candidates)-3)
        if right>cell.x0+max(55,caption.bbox.width*.7):
            return fitz.Rect(cell.x0,cell.y0,right,cell.y1),min(candidates)
    return cell,None


def _raster_ink_envelope(page, cell, caption, dpi=90):
    """Low-cost density proposal: ink connected to lower part of target cell.

    Uses horizontal/vertical ink projections rather than connected components;
    intentionally returns a *proposal* only. Requires numpy (installed with torch
    in most DINO environments; optional otherwise).
    """
    try:
        import numpy as np
    except ImportError:
        return None,dict(reason='numpy_unavailable')
    scale=dpi/72
    pix=page.get_pixmap(matrix=fitz.Matrix(scale,scale),clip=cell,alpha=False,colorspace=fitz.csGRAY)
    if pix.width<40 or pix.height<40:return None,dict(reason='small_roi')
    arr=np.frombuffer(pix.samples,dtype=np.uint8).reshape(pix.height,pix.stride)[:,:pix.width]
    ink=(arr<185)
    # Exclude the caption itself and page-level border if it intersects ROI.
    for edge in (0,1,2,3):
        if edge==0:ink[:2,:]=False
        elif edge==1:ink[-2:,:]=False
        elif edge==2:ink[:,:2]=False
        else:ink[:,-2:]=False
    row_density=ink.mean(axis=1)
    col_density=ink.mean(axis=0)
    # Avoid thin isolated lines; preserve the full visible occupied area.
    row_ids=np.flatnonzero(row_density>.008)
    col_ids=np.flatnonzero(col_density>.008)
    if len(row_ids)<12 or len(col_ids)<12:return None,dict(reason='insufficient_ink')
    # Density gaps above the caption can isolate schedules at the top.
    # Look for long low-density bands, then retain the bottom occupied band.
    active=row_density>.007
    gap=int(max(12,pix.height*.045))
    last=int(row_ids[-1]);top=int(row_ids[0])
    gaps=[]
    k=top
    while k<last:
        if not active[k]:
            j=k
            while j<=last and not active[j]:j+=1
            if j-k>=gap:gaps.append((k,j))
            k=j
        else:k+=1
    # Only split if a sizable lower cluster remains, and the gap is in top 70%.
    for a,b in reversed(gaps):
        if b < pix.height*.72 and last-b>pix.height*.22:
            top=b;break
    # Ignore low-density margins; these are not a precise geometry segmentation.
    x0=max(0,int(col_ids[0])-5);x1=min(pix.width,int(col_ids[-1])+6)
    y0=max(0,top-5);y1=min(pix.height,last+6)
    r=fitz.Rect(cell.x0+x0/scale,cell.y0+y0/scale,
                cell.x0+x1/scale,cell.y0+y1/scale)&cell
    if r.is_empty or r.width<40 or r.height<30:return None,dict(reason='invalid_envelope')
    return r,dict(reason='ink_density_proposal',row_gaps=len(gaps),ink_fraction=float(ink.mean()))


def _long_vertical_envelope(page, caption, base, graph):
    """Infer view width from long structural strokes, not caption width.

    Works best for a single large plan/elevation. Guarded by neighboring captions,
    separator boundaries and line lengths; never asserts semantic ownership.
    """
    cap = caption.bbox
    same_row = [n for n in graph['nodes'] if n['number'] != caption.number
                and abs(n['caption_bbox_pt'][1] - cap.y0) < max(18, cap.height * 1.5)]
    left_limit = page.rect.x0 + page.rect.width * .035
    right_limit = page.rect.x1 - page.rect.width * .035
    for n in same_row:
        x = n['caption_bbox_pt'][0]
        if x > cap.x1:
            right_limit = min(right_limit, (cap.x1 + x) / 2)
        elif x < cap.x0:
            left_limit = max(left_limit, (cap.x0 + n['caption_bbox_pt'][2]) / 2)
    # Exclude a right-hand title-block divider when one spans most of the page.
    for sep in graph['separators']:
        if sep['orientation'] != 'vertical':
            continue
        x = sep['position']
        if x > page.rect.x0 + page.rect.width * .55 and sep['end']-sep['start'] > page.rect.height * .82:
            right_limit = min(right_limit, x - 5)
    xs = []
    for d in page.get_drawings():
        for it in d['items']:
            if it[0] != 'l':
                continue
            a = it[1] * page.rotation_matrix
            b = it[2] * page.rotation_matrix
            height = abs(a.y - b.y)
            x = (a.x + b.x) / 2
            if abs(a.x-b.x) > 2.0 or height < base.height * .31:
                continue
            if not left_limit < x < right_limit:
                continue
            if min(a.y,b.y) > cap.y0 - base.height*.25:
                continue
            if max(a.y,b.y) < base.y0 + base.height*.2:
                continue
            xs.append(x)
    if len(xs) < 2:
        return None, {'reason': 'insufficient_long_verticals', 'count':len(xs)}
    xs.sort()
    # For a multi-view sheet, do not claim all columns belong to this caption.
    # Keep a large expansion only when caption is the sole view in its horizontal band.
    if same_row and (xs[-1] - xs[0]) > base.width * .9:
        return None, {'reason':'ambiguous_multi_view_columns', 'count':len(xs)}
    padding = min(page.rect.width*.035, max(13, (xs[-1]-xs[0])*.085))
    x0 = max(left_limit, xs[0]-padding)
    x1 = min(right_limit, xs[-1]+padding)
    if x1-x0 < 70:
        return None, {'reason':'too_narrow'}
    r = fitz.Rect(x0, base.y0, x1, base.y1) & page.rect
    return r, {'reason':'long_vertical_geometry', 'count':len(xs),
               'vertical_extent_pt':[xs[0],xs[-1]], 'padding_pt':padding}


def _ink_content_envelope(page, zone, caption, dpi=105):
    """Estimate vertical extent from visible ink within a geometry-derived zone.

    Uses percentile support to avoid relying on one stray text pixel. This
    envelope remains a reviewable proposal, not an exact object segmentation.
    """
    import numpy as np
    scale=dpi/72
    pix=page.get_pixmap(matrix=fitz.Matrix(scale,scale),clip=zone,alpha=False)
    a=np.frombuffer(pix.samples,dtype=np.uint8).reshape(pix.height,pix.width,pix.n)
    ink=(a[:,:,:3].min(axis=2)<165)
    if pix.width < 20 or pix.height < 20:
        return None
    # Ignore the perimeter / page border.
    ink[:2,:]=False; ink[-2:,:]=False; ink[:,:2]=False; ink[:,-2:]=False
    row_density=ink.mean(axis=1)
    ids=np.flatnonzero(row_density > max(.004,3/max(1,pix.width)))
    if len(ids)<15:
        return None
    y0=max(zone.y0,zone.y0+(int(ids[0])-5)/scale)
    y1=min(zone.y1,zone.y0+(int(ids[-1])+6)/scale)
    if y1-y0 < zone.height*.22:
        return None
    return fitz.Rect(zone.x0,y0,zone.x1,y1)


def region_proposals_v8(page,caps,target,graph):
    original,layout=region_proposals(page,caps,target)
    old_cell=original[0][1]
    # The old cell starts at the caption's x-coordinate; this is only an
    # anchor, not a drawing boundary. Recover left and right from long vectors.
    expanded, diag = _long_vertical_envelope(page,target,old_cell,graph)
    if expanded is not None:
        cell=expanded
        layout['width_source']='long_vertical_geometry'
    else:
        # If no reliable vector evidence exists, expand the search left with
        # explicit uncertainty instead of clipping the drawing at its caption.
        pad=min(page.rect.width*.10,max(target.bbox.width*.75,old_cell.width*.24))
        cell=fitz.Rect(max(page.rect.x0+page.rect.width*.015,old_cell.x0-pad),
                       old_cell.y0,old_cell.x1,old_cell.y1)
        layout['width_source']='padded_caption_search'
    # Interior wall strokes are NOT sheet dividers. Only use a far-right,
    # near-full-height separator as a title-block constraint.
    dividers=[s['position'] for s in graph['separators']
              if s['orientation']=='vertical'
              and s['position']>page.rect.width*.55
              and s['end']-s['start']>page.rect.height*.82]
    divider=min(dividers) if dividers else None
    if divider is not None and divider>cell.x0+50:
        cell=cell & fitz.Rect(page.rect.x0,page.rect.y0,divider-4,page.rect.y1)
    ink=_ink_content_envelope(page,cell,target)
    proposals=[('search_cell',cell)]
    if expanded is not None:
        proposals.append(('long_vertical_zone',expanded & cell))
    if ink is not None:
        proposals.append(('ink_content_zone',ink))
    layout.update(layout_graph_version=2,title_block_divider_x=divider,
                  structural_width_diagnostic=diag,
                  layout_method='caption_graph_long_vector_geometry_ink_extent')
    return proposals,layout


def _neighbor_constraints(page, captions, target, graph):
    """Soft ownership limits from adjacent caption anchors, not caption width.

    A neighbor only constrains a side when its anchor is aligned with the
    target on the orthogonal axis.  Previous caption rows constrain y only
    when their estimated horizontal columns overlap the target column.
    The limits are search-zone priors, never confirmed drawing boundaries.
    """
    bounds=page.rect
    rows=group_rows(captions,target)
    ri=next(i for i,r in enumerate(rows) if target in r)
    row=rows[ri]; k=row.index(target)
    tx=target.bbox.x0; cy=rect_center(target.bbox)[1]
    # Caption starts are more stable than title widths (short and long titles).
    # Divide the gap to the next caption, retaining room for dimensions.
    prev=row[k-1] if k else None
    nxt=row[k+1] if k+1<len(row) else None
    x0=bounds.x0+bounds.width*.025
    x1=bounds.x1-bounds.width*.025
    rules=[]
    if prev:
        x0=max((prev.bbox.x1+tx)*.5, tx-.16*(tx-prev.bbox.x0))
        rules.append(dict(side='left',neighbor=prev.number,kind='soft_caption_midpoint',at=round(x0,2)))
    if nxt:
        x1=(target.bbox.x1+nxt.bbox.x0)*.5 + .10*max(0,nxt.bbox.x0-target.bbox.x1)
        rules.append(dict(side='right',neighbor=nxt.number,kind='soft_caption_midpoint',at=round(x1,2)))
    # Only full-height, far-right vertical separators are credible title blocks.
    for sep in graph['separators']:
        if sep['orientation']=='vertical' and sep['end']-sep['start']>=bounds.height*.75:
            xx=sep['position']
            if xx>max(tx+bounds.width*.08,bounds.x0+bounds.width*.65):
                x1=min(x1,xx-3)
                rules.append(dict(side='right',kind='probable_title_block',at=round(xx-3,2)))
    # Infer each caption's horizontal ownership interval in each row.
    def interval(r,j):
        left=(r[j-1].bbox.x0+r[j].bbox.x0)*.5 if j else bounds.x0
        right=(r[j].bbox.x0+r[j+1].bbox.x0)*.5 if j+1<len(r) else bounds.x1
        return left,right
    y0=bounds.y0+bounds.height*.018
    y1=target.bbox.y0-max(1,target.bbox.height*.04)
    for previous in rows[:ri]:
        for j,c in enumerate(previous):
            a,b=interval(previous,j)
            overlap=max(0,min(x1,b)-max(x0,a))
            if (x0-12 <= rect_center(c.bbox)[0] <= x1+12) and overlap>max(18,.42*min(x1-x0,b-a)) and c.bbox.y1<target.bbox.y0:
                limit=c.bbox.y1+max(5,target.bbox.height*.15)
                if limit>y0:
                    y0=limit
                    rules.append(dict(side='top',neighbor=c.number,kind='soft_preceding_caption',at=round(limit,2)))
    # Search above the caption; don't use the next caption to clip its geometry.
    # A caption below is a separate view and is only an exclusion during ranking.
    if x1-x0<45 or y1-y0<35:
        raise ValueError('Neighbor graph cannot establish a useful search zone')
    zone=fitz.Rect(x0,y0,x1,y1)&bounds
    return zone,dict(rules=rules,neighbors={
        'left':prev.number if prev else None,'right':nxt.number if nxt else None,
        'above':[r['neighbor'] for r in rules if r['side']=='top'],
        'below':[c.number for rr in rows[ri+1:] for c in rr if
                 max(0,min(x1,c.bbox.x1)-max(x0,c.bbox.x0))>0][:6]},
        assumptions='caption midpoint limits are soft; geometry ownership is not proven')


def _neighbor_content_box(page, zone, caption, dpi=110):
    """Find high-support ink within the neighbor-constrained region.

    Ignore the caption itself and broad blank gutters. The returned rectangle
    is a proposal; text and dimension lines may influence it.
    """
    import numpy as np
    if zone.is_empty or zone.width<30 or zone.height<30:return None
    scale=dpi/72
    pix=page.get_pixmap(matrix=fitz.Matrix(scale,scale),clip=zone,alpha=False)
    arr=np.frombuffer(pix.samples,dtype=np.uint8).reshape(pix.height,pix.width,pix.n)
    ink=(arr[:,:,:3].min(axis=2)<180)
    ink[:2,:]=False;ink[-2:,:]=False;ink[:,:2]=False;ink[:,-2:]=False
    # Support thresholds adapt to wide / tall drawings. Single dimension
    # strokes count, but isolated specks do not.
    xs=np.flatnonzero(ink.sum(axis=0)>=max(4,int(pix.height*.008)))
    ys=np.flatnonzero(ink.sum(axis=1)>=max(4,int(pix.width*.008)))
    if len(xs)<12 or len(ys)<12:return None
    pad=max(5, min(zone.width,zone.height)*.015)
    r=fitz.Rect(zone.x0+xs[0]/scale-pad,zone.y0+ys[0]/scale-pad,
                zone.x0+xs[-1]/scale+pad,zone.y0+ys[-1]/scale+pad)&zone
    if r.width<zone.width*.20 or r.height<zone.height*.18:return None
    return r


def _leading_whitespace_boundary(page, zone, caption, dpi=95):
    """Find a substantial empty band immediately after the previous caption.

    Only accepts a leading gap, so blank regions *inside* a drawing cannot
    arbitrarily truncate the drawing. Returns (new_y0, diagnostics).
    """
    import numpy as np
    scale = dpi / 72.0
    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=zone,
                          colorspace=fitz.csGRAY, alpha=False)
    if pix.width < 20 or pix.height < 40:
        return None, {'reason': 'small_region'}
    a = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)[:, :pix.width]
    counts = (a < 190).sum(axis=1)
    threshold = max(2, int(pix.width * .004))
    blank = counts < threshold
    runs = []
    start = None
    for i, yes in enumerate(blank):
        if yes and start is None: start = i
        if not yes and start is not None:
            runs.append((start, i)); start = None
    if start is not None: runs.append((start, len(blank)))
    # Only a leading gap can be attributed to the previous caption.
    max_start = min(28.0, zone.height * .12)
    candidates = [(a, b) for a, b in runs
                  if a / scale <= max_start
                  and (b-a)/scale >= max(25.0, zone.height*.075)
                  and b/scale < zone.height*.65]
    if not candidates:
        return None, {'reason': 'no_significant_leading_whitespace'}
    a, b = max(candidates, key=lambda v: v[1]-v[0])
    new_top = zone.y0 + b/scale - 5.0
    if new_top >= zone.y1 - 45: return None, {'reason': 'too_close_to_caption'}
    return new_top, {'reason': 'leading_whitespace_after_predecessor',
                     'gap_y_pt': [round(zone.y0+a/scale,2), round(zone.y0+b/scale,2)],
                     'new_upper_limit_pt': round(new_top,2)}


def _ownership_band(page, captions, target, graph):
    """Find the closest preceding caption that shares the target's horizontal anchor.

    Caption starts and title widths vary dramatically. Earlier versions only
    considered predecessor caption *centers* inside the target's narrow search
    column; this missed 4C above 3C on Oakland A6.03. We instead require
    meaningful horizontal intersection with the TARGET CAPTION, not with an
    estimated whole drawing cell. This also protects large plans whose titles
    occupy a different column from smaller adjacent views.
    """
    zone, diagnostic = _neighbor_constraints(page, captions, target, graph)
    # V13: a caption's title width is NOT the view's width. In particular,
    # long hallway elevations can extend far past their short title text.
    # Keep the proven V12 vertical ownership band, but derive the horizontal
    # permissible region from the *next caption anchor*, not title midpoints.
    # These are soft constraints; they are not assertions of vector ownership.
    rows = group_rows(captions, target)
    row_index = next(i for i, row in enumerate(rows) if target in row)
    same_row = rows[row_index]
    position = same_row.index(target)
    right_neighbor = same_row[position+1] if position+1 < len(same_row) else None
    left_neighbor = same_row[position-1] if position else None
    widened_right = zone.x1
    if right_neighbor is not None:
        # Preserve the gap before the next view's number marker. Do not use
        # the right edge of the target's short title as a stopping condition.
        gap = max(4.0, min(14.0, page.rect.width * .004))
        widened_right = max(zone.x1, right_neighbor.bbox.x0 - gap)
    # A verified, near-full-height right-side divider still takes precedence.
    title_dividers = [sep['position'] for sep in graph['separators']
                      if sep['orientation'] == 'vertical'
                      and sep['end']-sep['start'] >= page.rect.height*.75
                      and sep['position'] > page.rect.width*.65]
    if title_dividers:
        widened_right = min(widened_right, min(title_dividers)-3)
    widened_right = min(widened_right, page.rect.x1-page.rect.width*.015)
    if widened_right > zone.x1 + 2:
        diagnostic['horizontal_expansion'] = dict(
            previous_right_pt=round(zone.x1,2),
            expanded_right_pt=round(widened_right,2),
            next_caption_number=right_neighbor.number if right_neighbor else None,
            next_caption_x0_pt=round(right_neighbor.bbox.x0,2) if right_neighbor else None,
            method='neighbor_anchor_not_title_width')
        zone = fitz.Rect(zone.x0, zone.y0, widened_right, zone.y1)
    ri = next(i for i, row in enumerate(rows) if target in row)
    # V16: predecessor ownership is determined by the candidate drawing's
    # HORIZONTAL SEARCH REGION, not overlap between two short caption titles.
    # This captures short labels such as "1 KEY PLAN" above a wider plan.
    # Reconsider the inherited top rather than treating an earlier heuristic as fact.
    zone = fitz.Rect(zone.x0, page.rect.y0 + page.rect.height*.018, zone.x1, zone.y1)
    diagnostic['rules'] = [r for r in diagnostic['rules'] if r['side'] != 'top']
    prior = []
    for row in rows[:row_index]:
        for j, c in enumerate(row):
            if c.bbox.y1 >= target.bbox.y0:
                continue
            # Estimate the predecessor column independently from its title width.
            left = c.bbox.x0
            right = row[j+1].bbox.x0 if j+1 < len(row) else page.rect.x1
            overlap = max(0, min(zone.x1,right)-max(zone.x0,left))
            fraction = overlap / max(1, min(zone.width,right-left))
            anchor = abs(c.bbox.x0-target.bbox.x0)
            alignment = max(0, 1-anchor/max(20,zone.width*.35))
            inside = zone.x0-12 <= c.bbox.x0 <= zone.x1+8
            top = c.bbox.y1 + max(5,target.bbox.height*.16)
            if top >= zone.y1-max(22,target.bbox.height*.7):
                continue
            trial = fitz.Rect(zone.x0,top,zone.x1,zone.y1)
            new_top, gap = _leading_whitespace_boundary(page,trial,target)
            gutter = float(new_top is not None)
            score = .40*fraction + .35*alignment + .15*float(inside) + .10*gutter
            accepted = fraction >= .35 and inside and score >= .60
            prior.append(dict(number=c.number,title=c.title,bbox_pt=_rect_list(c.bbox),
                score=round(score,3),column_overlap=round(fraction,3),alignment=round(alignment,3),
                anchor_inside=inside,gutter=gap,accepted=accepted,top=top,refined_top=new_top))
    eligible = [v for v in prior if v['accepted']]
    predecessor = max(eligible,key=lambda v:v['top']) if eligible else None
    diagnostic['ownership_predecessors'] = sorted(prior,key=lambda v:v['top'],reverse=True)
    diagnostic['ownership_rule'] = 'scored column overlap, anchor alignment and leading gutter'
    diagnostic['target_caption_anchor_pt'] = _rect_list(target.bbox)
    if predecessor:
        top = max(predecessor['top'],predecessor['refined_top'] or predecessor['top'])
        zone = fitz.Rect(zone.x0,top,zone.x1,zone.y1)
        diagnostic['vertical_ownership_predecessor'] = dict(predecessor,inferred_upper_limit_pt=top)
        diagnostic['rules'].append(dict(side='top',neighbor=predecessor['number'],kind='scored_predecessor',at=top))
    else:
        diagnostic['vertical_ownership_warning'] = 'no sufficiently supported predecessor; broad search retained'
    diagnostic['neighbors']['above'] = [predecessor['number']] if predecessor else []
    if zone.is_empty or zone.height < max(22.0, target.bbox.height * .7):
        raise ValueError('No unambiguous geometry band above target caption; review layout')
    diagnostic['ownership_band_pt'] = _rect_list(zone)
    return zone, diagnostic


def _target_ink_components(page, zone, caption, dpi=120):
    """Find ink in the target band; preserve full width including annotations.

    Morphology closes small CAD line breaks, but only within the neighbor band.
    This is a geometric proposal, not semantic segmentation.
    """
    import numpy as np
    scale=dpi/72
    pix=page.get_pixmap(matrix=fitz.Matrix(scale,scale),clip=zone,alpha=False,colorspace=fitz.csGRAY)
    arr=np.frombuffer(pix.samples,dtype=np.uint8).reshape(pix.height,pix.stride)[:,:pix.width]
    ink=(arr<195).astype('uint8')
    ink[:2,:]=0;ink[-2:,:]=0;ink[:,:2]=0;ink[:,-2:]=0
    # Quantiles protect against a few isolated page marks, while preserving
    # distant dimensions at the left and right of the view.
    col=ink.sum(axis=0);row=ink.sum(axis=1)
    xx=np.flatnonzero(col>=max(3,int(pix.height*.006)))
    yy=np.flatnonzero(row>=max(3,int(pix.width*.006)))
    if len(xx)<12 or len(yy)<12:return None,{'reason':'insufficient_ink'}
    margin=max(4, min(zone.width,zone.height)*.012)
    rect=fitz.Rect(zone.x0+xx[0]/scale-margin,zone.y0+yy[0]/scale-margin,
                   zone.x0+(xx[-1]+1)/scale+margin,zone.y0+(yy[-1]+1)/scale+margin)&zone
    return rect,{'reason':'local_ink_extent','ink_fraction':float(ink.mean())}


def _owned_dino_candidate(candidate, zone, caption, evidence):
    """Reject visually plausible boxes assigned to a different drawing row."""
    if candidate.is_empty:return False,'empty'
    inside=(candidate&zone).get_area()/max(1,candidate.get_area())
    if inside<.96:return False,'crosses_neighbor_band'
    if candidate.y1>caption.bbox.y0+max(2,caption.bbox.height*.08):
        return False,'crosses_target_caption'
    if evidence is not None:
        overlap=(candidate&evidence).get_area()/max(1,evidence.get_area())
        if overlap<.70:return False,'incomplete_target_ink'
        if (candidate&evidence).width/max(1,evidence.width)<.78:
            return False,'insufficient_width'
    return True,'accepted'


def region_proposals_neighbor(page,caps,target,graph):
    zone,diagnostics=_ownership_band(page,caps,target,graph)
    content,ink_diag=_target_ink_components(page,zone,target)
    proposals=[('owned_target_band',zone)]
    if content is not None:proposals.append(('owned_ink_envelope',content))
    diagnostics['ink_diagnostic']=ink_diag
    diagnostics['layout_method']='caption_ownership_band_neighbor_graph_local_ink'
    return proposals,diagnostics

def analyze_sheet_v16(page, caps, graph):
    """Global raster component ownership. All coordinates are display points.
    Caption rows are soft evidence, not mandatory horizontal cuts.
    """
    import numpy as np
    import cv2
    scale=min(1.5, 3200/max(page.rect.width,page.rect.height))
    pix=page.get_pixmap(matrix=fitz.Matrix(scale,scale),alpha=False)
    rgb=np.frombuffer(pix.samples,np.uint8).reshape(pix.height,pix.width,3)
    ink=((rgb.min(axis=2)<210)&~((rgb[:,:,0]>220)&(rgb[:,:,1]>220)&(rgb[:,:,2]<220))).astype('uint8')
    lines=[]
    for b in page.get_text('dict')['blocks']:
        for l in b.get('lines',[]):
            lines.append((' '.join(s['text'] for s in l['spans']),fitz.Rect(l['bbox'])*page.rotation_matrix))
    def bounds(r):
        return (max(0,int(r.x0*scale)),max(0,int(r.y0*scale)),min(pix.width,int(math.ceil(r.x1*scale))),min(pix.height,int(math.ceil(r.y1*scale))))
    def erase(r):
        x,y,X,Y=bounds(r); ink[y:Y,x:X]=0
    evidence=[]; valid=[]
    for c in caps:
        r=c.bbox; h=r.height
        support=[t for t,b in lines if r.y1-h*.35<=b.y0<=r.y1+h*1.6 and r.x0-h<=b.x0<=r.x1+h*2 and re.search(r'ARCH\s*REF|\bSCALE\b|\bNTS\b|\d\s*/\s*\d.*=|\d\s*[\"\'].*=',t,re.I)]
        evidence.append(dict(number=c.number,title=c.title,bbox_pt=list(r),support=support))
    supported=[c for c,e in zip(caps,evidence) if e['support']]
    for c,e in zip(caps,evidence):
        # Reject only as a neighbor when a consistent caption convention exists.
        style=any(.85<=c.bbox.height/max(1,s.bbox.height)<=1.18 for s in supported)
        e['credible']=bool(e['support'] or not supported or style)
        if e['credible']:valid.append(c)
    # Detect page frame and full-width separators, not ordinary drawing strokes.
    W,H=page.rect.width,page.rect.height
    vertical=[s for s in graph['separators'] if s['orientation']=='vertical' and s['end']-s['start']>.72*H]
    left=max([s['position'] for s in vertical if s['position']<min((c.bbox.x0 for c in valid),default=W*.1) and s['position']<W*.2]+[0])
    right=min([s['position'] for s in vertical if s['position']>max((c.bbox.x1 for c in valid),default=W*.8) and s['position']>W*.65]+[W])
    separators=[s for s in graph['separators'] if s['orientation']=='horizontal' and s['end']-s['start']>.80*(right-left) and s['start']<=left+W*.04 and s['end']>=right-W*.04]
    for s in separators:
        erase(fitz.Rect(s['start']-2,s['position']-2,s['end']+2,s['position']+2))
    # V19: raster fallback for sheet frame / title-block border lines that are
    # not reported as vector separators (e.g. drawn as rectangles or curves).
    colfrac=ink.mean(axis=0)
    for xi in np.where(colfrac>.9)[0]:
        xp=xi/scale
        if xp<W*.2 and xp<min((c.bbox.x1 for c in valid),default=W*.1):left=max(left,xp)
        if xp>W*.65 and xp>max((c.bbox.x0 for c in valid),default=W*.8):right=min(right,xp)
    erase(fitz.Rect(0,0,left+2,H));erase(fitz.Rect(right-2,0,W,H))
    # Remove caption bands locally, including underlines and scale/reference lines.
    for c in valid:
        r=c.bbox; h=r.height
        erase(fitz.Rect(r.x0-h*.2,r.y0-1,r.x1+h*.4,r.y1+h*.65))
        # Remove long caption underlines that extend beyond the title text.
        for sep in graph['separators']:
            if sep['orientation']=='horizontal' and r.y0<=sep['position']<=r.y1 and sep['start']>=r.x0-h and sep['start']<=r.x1:
                erase(fitz.Rect(sep['start']-1,sep['position']-2,sep['end']+1,sep['position']+2))
    for row in group_rows(valid,valid[0]) if valid and abs(valid[0].direction[0])>=abs(valid[0].direction[1]) else []:
        y0=min(c.bbox.y0 for c in row); y1=max(c.bbox.y1 for c in row)
        x,y,X,Y=bounds(fitz.Rect(left,y0,right,y1))
        strip=ink[y:Y,x:X]
        if strip.size:
            horizontal=cv2.morphologyEx(strip,cv2.MORPH_OPEN,np.ones((1,max(15,round(35*scale))),np.uint8))
            strip[horizontal>0]=0
    # Remove dense text blocks headed by common non-view section labels.
    excluded=[]
    vector_drawings=page.get_drawings()
    for t,r in lines:
        if re.fullmatch(r'\s*(GENERAL NOTES|KEYNOTES|MATERIALS|FINISH SCHEDULE|HARDWARE SCHEDULE|NOTES?\s*:?|GENERAL NOTES?\s*:|.{0,40}\bLEGEND\b.{0,10}|SYMBOLS?\s*:?)\s*',t,re.I):
            # Use enclosing ruled rectangle if available, otherwise only text.
            candidates=[]
            for d in vector_drawings:
                q=fitz.Rect(d['rect'])*page.rotation_matrix
                if q.contains(r) and q.width>r.width and q.height>r.height*2 and q.get_area()<W*H*.15:candidates.append(q)
            if candidates:
                q=min(candidates,key=lambda q:q.get_area())
            else:
                # V19: no ruled frame - grow over the text block that follows the heading
                # (lines below, left-aligned near the heading, small vertical gaps).
                q=fitz.Rect(r); lh=max(4,r.height); grown=True
                while grown:
                    grown=False
                    for t2,r2 in lines:
                        if not t2.strip() or q.contains(r2):continue
                        if r2.y0>=q.y1-1 and r2.y0-q.y1<=lh*1.6 and q.x0-lh*6<=r2.x0<=q.x1 and r2.height<=lh*1.6 and not any((r2&cc.bbox).get_area()>0 for cc in valid):
                            q|=r2; grown=True
                if q==r:q=r
            excluded.append(list(q));erase(q)
    # Connected components after modest dilation connect nearby drafting strokes.
    kernel=max(2,round(2*scale)); merged=cv2.dilate(ink,np.ones((kernel,kernel),np.uint8))
    n,labels,stats,cent=cv2.connectedComponentsWithStats(merged,8)
    components=[]
    for i,(x,y,w,h,a) in enumerate(stats[1:],1):
        if a<8 or w<2 or h<2:continue
        yy,xx=np.where((labels[y:y+h,x:x+w]==i)&(ink[y:y+h,x:x+w]>0))
        if not len(xx):continue
        r=fitz.Rect((x+xx.min())/scale,(y+yy.min())/scale,(x+xx.max()+1)/scale,(y+yy.max()+1)/scale)
        if r.width>W*.85 or r.height>H*.85:continue
        components.append(dict(rect=r,ink=int(len(xx))))
    # First pass: assign major geometry using caption anchors, vertical distance,
    # intervening caption rows and confirmed sheet-wide separators.
    owners={id(c):[] for c in valid}
    def cost(r,c):
        b=c.bbox; h=max(8,b.height); cx=(r.x0+r.x1)/2
        if r.y1>b.y0+h*.75:return float('inf')
        if r.y0>=b.y0-h*.55:return float('inf')
        if any(o is not c and o.bbox.y0>r.y0 and o.bbox.y0<b.y0-h and o.bbox.x0>=r.x0-h and o.bbox.x0<=r.x1+h for o in valid):return float('inf')
        if any(r.y1<s['position']<b.y0 and s['start']<=cx<=s['end'] for s in separators):return float('inf')
        gap=max(0,b.y0-r.y1)
        dx=max(0,r.x0-b.x0,b.x0-r.x1)
        # A caption located far inside another wide view is less plausible.
        anchor=abs(r.x0-b.x0)
        return gap+3.0*dx+.65*anchor
    for g in components:
        r=g['rect']; ranked=sorted(((cost(r,c),i,c) for i,c in enumerate(valid)),key=lambda x:x[:2])
        if ranked and math.isfinite(ranked[0][0]):
            g['owner']=ranked[0][2];g['margin']=ranked[1][0]-ranked[0][0] if len(ranked)>1 else float('inf')
            owners[id(g['owner'])].append(g)
    proposals={}
    hc=statistics.median([max(8,c.bbox.height) for c in valid]) if valid else 12
    def rgap(a,b):return math.hypot(max(0,a.x0-b.x1,b.x0-a.x1),max(0,a.y0-b.y1,b.y0-a.y1))
    def caption_between(c,a,b):
        # another caption row lying vertically between two rects that share x-range
        lo,hi=min(a.y1,b.y1),max(a.y0,b.y0)
        return any(o is not c and lo<o.bbox.y0<hi and o.bbox.x0<max(a.x1,b.x1) and o.bbox.x1>min(a.x0,b.x0) for o in valid)
    cores={}; members={}
    text_rects=[r for t,r in lines if t.strip()]
    def textlike(q):
        cov=sum((q&t).get_area() for t in text_rects if t.intersects(q))
        return cov>.45*max(1,q.get_area())
    def geometric(q):
        if (q.width>.6*(right-left) and q.height<.02*H) or (q.height>.75*H and q.width<.02*W):return False
        if textlike(q):return False
        return min(q.width,q.height)>=.7*hc and max(q.width,q.height)>=2*hc
    # V19 step A: geometry core = seed + owned major geometry, joined across
    # small gaps and across break lines (vertically stacked, x-overlapping).
    for c in valid:
        gs=owners[id(c)]; h=max(8,c.bbox.height)
        major=[g for g in gs if g['rect'].width>=h*1.5 and g['rect'].height>=h*.7]
        if not major:continue
        seed=min(major,key=lambda g:cost(g['rect'],c)-min(50,math.sqrt(g['ink'])))
        r=fitz.Rect(seed['rect']); accepted=[seed]
        if r.y0>=c.bbox.y0-h*.7:continue
        geo=[g for g in gs if geometric(g['rect'])]
        changed=True; it=0
        while changed and it<30:
            changed=False; it+=1
            for g in geo:
                if any(g is a for a in accepted):continue
                q=g['rect']
                if q.y0>=c.bbox.y0-h*.55 or q.y1>c.bbox.y0+h*.75:continue
                if any(o is not c and o.bbox.y0-h*.5<=q.y1 and o.bbox.y1+h*.5>=q.y0 and o.bbox.x0<q.x1 and o.bbox.x1>q.x0 for o in valid):continue
                dx=max(0,q.x0-r.x1,r.x0-q.x1);dy=max(0,q.y0-r.y1,r.y0-q.y1)
                near=dx<=h*1.4 and dy<=h*1.1
                ov=min(r.x1,q.x1)-max(r.x0,q.x0)
                stacked=ov>=.5*min(r.width,q.width) and dy<=4*hc and not caption_between(c,r,q)
                if (near or stacked) and not (not near and caption_between(c,r,q)):
                    r|=q;accepted.append(g);changed=True
        cores[id(c)]=r; members[id(c)]=accepted
    # V19 step B: attach annotations (leader notes, dimensions, tags, bubbles)
    # to the nearest geometry core rather than the nearest caption anchor.
    taken=set(id(g) for v in members.values() for g in v)
    bycap={id(c):c for c in valid}
    attached={k:[] for k in cores}; ambiguous=[]
    blocks=[fitz.Rect(o.bbox.x0-o.bbox.height*.8,o.bbox.y0-o.bbox.height*.4,o.bbox.x1+o.bbox.height*.4,o.bbox.y1+o.bbox.height*1.1) for o in valid]
    # include each caption's scale / ARCH REF line (often wider than the title)
    _sup=re.compile(r'ARCH\.?\s*REF|\bSCALE\b|\bNTS\b|\d\s*/\s*\d.*=|\d\s*["\'].*=',re.I)
    for i,o2 in enumerate(valid):
        hh=o2.bbox.height
        for t,lr in lines:
            if _sup.search(t) and o2.bbox.y1-hh*.35<=lr.y0<=o2.bbox.y1+hh*1.6 and o2.bbox.x0-hh*1.5<=lr.x0<=o2.bbox.x1+hh*2:
                blocks[i]|=fitz.Rect(lr.x0-2,lr.y0-2,lr.x1+2,lr.y1+2)
    # Distance is measured to the nearest owned ink component, not to the
    # union rectangle, so L-shaped or sparse views do not claim empty corners.
    inkrects={k:np.array([list(g['rect']) for g in members[k]],float) for k in cores}
    def add_rect(k,q):inkrects[k]=np.vstack([inkrects[k],[list(q)]])
    def inkgap(q,k):
        R=inkrects[k]
        dx=np.maximum(0,np.maximum(R[:,0]-q.x1,q.x0-R[:,2]));dy=np.maximum(0,np.maximum(R[:,1]-q.y1,q.y0-R[:,3]))
        return float(np.sqrt(dx*dx+dy*dy).min())
    def best(q):
        ranked=[]
        for k,r in cores.items():
            c=bycap[k]
            if q.y0>=c.bbox.y0 or q.y1>c.bbox.y1+hc*.5:continue
            if caption_between(c,r,q) and not (r.y0<=q.y0 and q.y1<=r.y1):continue
            if rgap(q,r)>4*hc:continue
            ranked.append((inkgap(q,k),k))
        ranked.sort(key=lambda t:t[0]); return ranked
    frame_like=lambda q:(q.width>.6*(right-left) and q.height<.02*H) or (q.height>.75*H and q.width<.02*W)
    pool=[g for g in components if id(g) not in taken and not frame_like(g['rect']) and left<=g['rect'].x0 and g['rect'].x1<=right and not any((g['rect']&b).get_area()>0 for b in blocks)]
    for ring in (0,.5,1,1.5,2,3,4):
        limit=ring*hc
        for _ in range(40):
            todo=[]
            for g in pool:
                if id(g) in taken:continue
                ranked=best(g['rect'])
                if not ranked or ranked[0][0]>limit:continue
                todo.append((ranked[0][0],ranked,g))
            if not todo:break
            todo.sort(key=lambda t:t[0]); changed=False
            for d,ranked,g in todo:
                ranked=best(g['rect']); d,k=ranked[0]
                if d>limit:continue
                if len(ranked)>1 and d>0 and ranked[1][0]<d*1.5+.1*hc:
                    taken.add(id(g)); ambiguous.append(list(g['rect'])); continue
                cand=cores[k]|g['rect']
                if any(o2 is not bycap[k] and (cand&blocks[i2]).get_area()>.3*blocks[i2].get_area() and (cores[k]&blocks[i2]).get_area()<=.3*blocks[i2].get_area() for i2,o2 in enumerate(valid)):
                    continue
                if any(j!=k and inkgap(g['rect'],j)<=0 for j in cores):
                    taken.add(id(g)); continue
                cores[k]=cand; attached[k].append(g); add_rect(k,g['rect']); taken.add(id(g)); changed=True
            if not changed:break
    for c in valid:
        k=id(c)
        if k not in cores:continue
        r=cores[k]; h=max(8,c.bbox.height); pad=max(3,h*.16)
        y1=r.y1+pad if r.y1>c.bbox.y0 else min(c.bbox.y0-1,r.y1+pad)
        r=fitz.Rect(r.x0-pad,r.y0-pad,r.x1+pad,y1)&page.rect
        if r.is_empty:continue
        proposals[k]=(r,members[k]+attached[k])
    return dict(valid=valid,evidence=evidence,proposals=proposals,components=components,separators=separators,excluded=excluded,frame=[left,right],scale=scale,ambiguous_annotations=ambiguous)


def region_proposals_v16(page,caps,target,graph,analysis):
    item=analysis['proposals'].get(id(target))
    if item is None:
        p,d=region_proposals_neighbor(page,analysis['valid'] if target in analysis['valid'] else caps,target,graph)
        d.update(method='v15_fallback_review',caption_validation=analysis['evidence']);return p,d
    r,owned=item; h=target.bbox.height
    conflicts=[]
    for c in analysis['valid']:
        if c is target:continue
        other=analysis['proposals'].get(id(c))
        if other and (r&other[0]).get_area()>0:conflicts.append(c.number)
    predecessors=[c.number for c in analysis['valid'] if c.bbox.y1<r.y0 and c.bbox.x0<r.x1 and c.bbox.x1>r.x0]
    # Confidence is evidence status, not a calibrated probability.
    edges={}
    for side,v in zip(('left','top','right','bottom'),r):
        axis=0 if side in ('left','right') else 1
        near=[g for g in analysis['components'] if g.get('owner') is not target and abs((g['rect'].x1 if side=='left' else g['rect'].x0 if side=='right' else g['rect'].y1 if side=='top' else g['rect'].y0)-v)<h*.3 and (min(r.y1,g['rect'].y1)>max(r.y0,g['rect'].y0) if axis==0 else min(r.x1,g['rect'].x1)>max(r.x0,g['rect'].x0))]
        edges[side]=dict(status='review_required',coordinate_pt=float(v),evidence='owned_component_envelope',nearby_competing_components=len(near))
    diag=dict(method='global_component_ownership_v16',caption_validation=analysis['evidence'],owned_components=len(owned),competing_regions=conflicts,predecessors=predecessors,structural_separators=analysis['separators'],excluded_regions=analysis['excluded'],edge_validation=edges,ink_fill_fraction=min(1,sum(g['ink'] for g in owned)/max(1,r.get_area()*analysis['scale']**2)),review_required=True)
    return [('global_owned_geometry',r),('owned_ink_envelope',r)],diag

def export_v16(pdf_path,target,out_dir,use_dino=False,dpi=130,floor=.08,include_caption=False,page_number=None,caption_index=None,title_contains=None, sheet_cache=None):
    drawing,sheet=parse_target(target)
    out=Path(out_dir);out.mkdir(parents=True,exist_ok=True)
    with fitz.open(pdf_path) as doc:
        if page_number is not None:
            idx = page_number - 1
            if idx < 0 or idx >= len(doc):
                raise ValueError(f"Page {page_number} out of range; PDF has {len(doc)} pages")
        else:
            if sheet == 'UNKNOWN':
                raise ValueError("Provide --page N or a real sheet identifier with --sheet")
            idx = find_sheet(doc, sheet)
        page=doc[idx]
        if sheet_cache is None:
            caps=extract_captions(page)
            graph=build_layout_graph(page,caps)
            analysis=analyze_sheet_v16(page,caps,graph)
        else:
            caps,graph,analysis=sheet_cache
        (out/'caption_diagnostics.json').write_text(json.dumps([c.to_json() for c in caps],indent=2))
        matches=[c for c in analysis['valid'] if c.number==drawing]
        if not matches: matches=[c for c in caps if c.number==drawing]
        # A drawing number can appear more than once, including false matches.
        # Never silently choose a candidate if its identity is ambiguous.
        choices = sorted(matches, key=lambda c: (round(c.bbox.y0, 2), round(c.bbox.x0, 2)))
        diagnostics = [dict(index=i+1, **c.to_json()) for i,c in enumerate(choices)]
        (out/'matching_captions.json').write_text(json.dumps(diagnostics, indent=2), encoding='utf-8')
        if title_contains:
            needle = title_contains.casefold()
            choices = [c for c in choices if needle in c.title.casefold()]
        if caption_index is not None:
            original = sorted(matches, key=lambda c: (round(c.bbox.y0, 2), round(c.bbox.x0, 2)))
            if not 1 <= caption_index <= len(original):
                raise ValueError(f"--caption-index must be between 1 and {len(original)}")
            cap = original[caption_index - 1]
            if cap not in choices:
                raise ValueError("Selected caption conflicts with --title-contains")
        elif len(choices) == 1:
            cap = choices[0]
        else:
            # Draw an overlay to make selecting the right caption straightforward.
            scale = min(1.6, 2300/max(page.rect.width, page.rect.height))
            pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
            im = Image.frombytes('RGB', (pix.width, pix.height), pix.samples)
            pen = ImageDraw.Draw(im)
            for i, c in enumerate(choices, 1):
                r = c.bbox
                pen.rectangle([round(v*scale) for v in r], outline='#E85D04', width=5)
                pen.text((round(r.x0*scale), max(0,round(r.y0*scale)-17)), f"MATCH {i}", fill='#C43B00')
            im.save(out/'matching_captions.png')
            summary = '; '.join(f"{i}: {c.title[:70]}" for i,c in enumerate(choices,1))
            raise ValueError(f"Drawing {drawing} has {len(choices)} candidate captions on page {idx+1}. "
                             f"Candidates: {summary}. Inspect matching_captions.png / .json; "
                             f"rerun with --caption-index N or --title-contains TEXT. "
                             f"No DINO inference was performed.")
        (out/'layout_graph.json').write_text(json.dumps(graph,indent=2))
        proposals,layout=region_proposals_v16(page,caps,cap,graph,analysis)
        cell=proposals[0][1]
        dino_roi=fitz.Rect(cell.x0-30,cell.y0-30,cell.x1+30,cell.y1+30)&page.rect
        dets=run_dino(page,dino_roi,dpi,floor) if use_dino else []
        ranked=rank_dino(dets,cell,cap,[c for c in caps if c is not cap])
        vector_box=None
        ink_box=next((r for n,r in proposals if n=='owned_ink_envelope'),None)
        evidence=ink_box if ink_box is not None else (vector_box if vector_box is not None else cell)
        selected=None;completeness=None
        rejected=[]
        for _,d in ranked:
            b=d.get('raw_bbox',d['bbox'])
            accepted,reason=_owned_dino_candidate(b,cell,cap,evidence)
            if not accepted:
                rejected.append(dict(bbox_pt=_rect_list(b),reason=reason))
                continue
            completeness=candidate_completeness(b,evidence,cell)
            # A narrow DINO proposal must not override a complete vector zone.
            width_coverage=(b & evidence).width/max(1.0,evidence.width)
            height_coverage=(b & evidence).height/max(1.0,evidence.height)
            if completeness is not None and completeness>=.82 and width_coverage>=.87 and height_coverage>=.87:
                selected=b;break
        if selected is not None:
            geom,box=separate_geometry_and_export(selected,cap,cell,False)
            source='dino_complete_candidate';status='DINO_CANDIDATE_REVIEW_REQUIRED'
        else:
            geom=None
            box=evidence
            source=('global_component_geometry_proposal' if layout.get('method')=='global_component_ownership_v16' else 'v15_fallback_proposal')
            status='GEOMETRY_PROPOSAL_REVIEW_REQUIRED'
        # The caption-inclusive export may extend below the geometry search cell.
        if include_caption:
            margin=max(3.0,cap.bbox.height*.25)
            box=fitz.Rect(min(box.x0,cap.bbox.x0-margin),box.y0,
                          max(box.x1,cap.bbox.x1+margin),
                          max(box.y1,cap.bbox.y1+margin))&page.rect
        unrotated=box*page.derotation_matrix
        result=dict(target=f'{drawing}/{sheet}',page_number=idx+1,title=cap.title,
                    caption_bbox_pt=_rect_list(cap.bbox),search_roi_pt=_rect_list(cell),
                    roi_proposals=[dict(name=n,bbox_pt=_rect_list(r)) for n,r in proposals],
                    bbox_pt=_rect_list(box),bbox_unrotated_pt=_rect_list(unrotated),
                    geometry_bbox_pt=_rect_list(geom) if geom is not None else None,
                    page_rotation=page.rotation, sheet_verified=page_number is None,
                    status=status,boundary_source=source,dino_candidate_count=len(dets),
                    dino_vector_coverage=completeness,dino_rejected_candidates=rejected,include_caption=include_caption,layout=layout,
                    graph_file='layout_graph.json')
        (out/'result.json').write_text(json.dumps(result,indent=2))
        scale=min(1.6,2300/max(page.rect.width,page.rect.height))
        pix=page.get_pixmap(matrix=fitz.Matrix(scale,scale),alpha=False)
        im=Image.frombytes('RGB',(pix.width,pix.height),pix.samples)
        pen=ImageDraw.Draw(im)
        def rect(r,color,width):pen.rectangle([round(v*scale) for v in r],outline=color,width=width)
        rect(cell,'#E69F00',4)
        for name,r in proposals[1:]:rect(r,'#06A6B1' if name=='owned_ink_envelope' else '#8B5CF6',3)
        rect(cap.bbox,'#0B65D8',5)
        rect(box,'#D97706',5)
        im.save(out/'overlay.png')
        crop=fitz.open();crop.insert_pdf(doc,from_page=idx,to_page=idx)
        crop[0].set_cropbox(unrotated + (page.cropbox.x0, page.cropbox.y0, page.cropbox.x0, page.cropbox.y0))
        crop.save(out/'target_crop.pdf',garbage=4,deflate=True);crop.close()
        return result


def main():
    p=argparse.ArgumentParser(description='Sheet understanding V16 with global component ownership')
    p.add_argument('pdf')
    p.add_argument('view', help='Drawing number, e.g. 1 or 1C, or DRAWING/SHEET')
    p.add_argument('--page', type=int, default=None, help='1-based PDF page number')
    p.add_argument('--sheet', default='UNKNOWN', help='Sheet identifier when --page is omitted')
    p.add_argument('--caption-index', type=int, default=None, help='Select numbered candidate from matching_captions.json')
    p.add_argument('--title-contains', default=None, help='Filter duplicate drawing captions by title text')
    p.add_argument('--out',default='target_output_v16')
    p.add_argument('--use-dino',action='store_true');p.add_argument('--dpi',type=int,default=130)
    p.add_argument('--floor',type=float,default=.08);p.add_argument('--include-caption',action='store_true')
    a=p.parse_args()
    target = a.view if '/' in a.view else f'{a.view}/{a.sheet}'
    print(json.dumps(export_v16(a.pdf,target,a.out,a.use_dino,a.dpi,a.floor,
                               a.include_caption,a.page,a.caption_index,a.title_contains),indent=2))


import statistics, collections
def gap(a,b):
    return math.hypot(max(0,a.x0-b.x1,b.x0-a.x1),max(0,a.y0-b.y1,b.y0-a.y1))
def area(r): return max(0,r.get_area())
def profile(page,analysis):
    heights=[c.bbox.height for c in analysis['valid'] if c.bbox.height>0]
    h=statistics.median(heights) if heights else 12
    return {'caption_height':h,'connection_tolerance':max(.6,min(3,h*.10)), 'search_margin':max(8,min(65,h*2)), 'padding':max(1,h*.08)}
def refine_phase1(page,analysis):
    p=profile(page,analysis); tol=p['connection_tolerance']; margin=p['search_margin']; pad=p['padding']
    # Individual straight vector segments, not whole CAD path bounding boxes.
    segments=[]
    for d in page.get_drawings():
        for item in d['items']:
            if item[0]!='l': continue
            a,b=[q*page.rotation_matrix for q in item[1:3]]
            length=abs(a-b)
            if length<tol or length>max(page.rect.width,page.rect.height)*.35: continue
            r=fitz.Rect(min(a.x,b.x)-.15,min(a.y,b.y)-.15,max(a.x,b.x)+.15,max(a.y,b.y)+.15)
            segments.append((a,b,r))
    texts=[]
    for b in page.get_text('dict')['blocks']:
        for l in b.get('lines',[]):
            texts.append((' '.join(s['text'] for s in l['spans']),fitz.Rect(l['bbox'])*page.rotation_matrix))
    original={k:fitz.Rect(x[0]) for k,x in analysis['proposals'].items()}; diagnostics={}
    for c in analysis['valid']:
        key=id(c)
        if key not in original:continue
        base=original[key]; box=fitz.Rect(base); accepted=[]; rejected=[]
        neighbors=[r for k,r in original.items() if k!=key]; forbidden=[o.bbox for o in analysis['valid'] if o is not c]+[fitz.Rect(r) for r in analysis['excluded']]
        search=fitz.Rect(base.x0-margin,base.y0-margin,base.x1+margin,min(c.bbox.y0-1,base.y1+margin)) & page.rect
        local=[(a,b,r) for a,b,r in segments if search.contains(r)]
        def safe(q):
            candidate=(box|q)&page.rect
            if not search.contains(candidate):return 'outside_adaptive_search'
            if area(candidate)>area(base)*1.22:return 'area_growth_limit'
            if any(area(candidate&n)>area(box&n)+.1 for n in neighbors+forbidden):return 'neighbor_or_excluded_region'
            if any(candidate.y0<s['position']<candidate.y1 and not box.y0<s['position']<box.y1 for s in analysis['separators']):return 'structural_separator'
            return None
        # Only recover a crossing vector when an endpoint is inside the baseline
        # and the other endpoint is outside. Do not chain from arbitrary ink.
        for a,b,r in local:
            if base.contains(r) or not (base.contains(a) != base.contains(b)):continue
            outside=b if base.contains(a) else a
            q=fitz.Rect(r.x0-pad,r.y0-pad,r.x1+pad,r.y1+pad)
            related=[]
            for text,t in texts:
                if search.contains(t) and not base.contains(t) and gap(t,fitz.Rect(outside.x-.1,outside.y-.1,outside.x+.1,outside.y+.1))<=tol*2 and not any(area(t&f)>0 for f in forbidden):
                    related.append(text);q|=t
            reason=safe(q)
            record={'segment':list(r),'related_text':related,'candidate':list(q)}
            if reason:rejected.append(dict(record,reason=reason));continue
            box|=q;accepted.append(record)
        diagnostics[key]={'profile':p,'baseline_bbox':list(base),'refined_bbox':list(box),'accepted':accepted,'rejected':rejected,'status':'review_required'}
    # Resolve simultaneous expansions conservatively; revert both if new overlap.
    keys=list(diagnostics)
    for i,k in enumerate(keys):
        for j in keys[i+1:]:
            a,b=diagnostics[k],diagnostics[j]
            if area(fitz.Rect(a['refined_bbox'])&fitz.Rect(b['refined_bbox']))>area(original[k]&original[j])+.1:
                for z in (a,b):z['refined_bbox']=z['baseline_bbox'];z['rollback']='simultaneous_overlap'
    return diagnostics


def refine_phase2(page, analysis):
    diag=refine_phase1(page,analysis)
    prof=profile(page,analysis); tol=prof['connection_tolerance']; margin=prof['search_margin']; pad=prof['padding']
    segments=[]; index=collections.defaultdict(list)
    def cell(p):return (math.floor(p.x/tol),math.floor(p.y/tol))
    for path in page.get_drawings():
        for item in path['items']:
            if item[0]!='l':continue
            a,b=[q*page.rotation_matrix for q in item[1:3]]
            if not tol<=abs(a-b)<=max(page.rect.width,page.rect.height)*.35:continue
            r=fitz.Rect(min(a.x,b.x)-.15,min(a.y,b.y)-.15,max(a.x,b.x)+.15,max(a.y,b.y)+.15)
            i=len(segments);segments.append((a,b,r))
            for q in (a,b):index[cell(q)].append((i,q))
    texts=[(' '.join(s['text'] for s in l['spans']),fitz.Rect(l['bbox'])*page.rotation_matrix) for b in page.get_text('dict')['blocks'] for l in b.get('lines',[])]
    def adjacent(q):
        x,y=cell(q)
        for dx in (-1,0,1):
            for dy in (-1,0,1):
                for i,p in index[x+dx,y+dy]:
                    if abs(p-q)<=tol:yield i,p
    initial={k:fitz.Rect(d['refined_bbox']) for k,d in diag.items()}
    for c in analysis['valid']:
        k=id(c)
        if k not in diag:continue
        d=diag[k];base=fitz.Rect(d['baseline_bbox']);start=initial[k];box=fitz.Rect(start)
        search=fitz.Rect(base.x0-margin,base.y0-margin,base.x1+margin,min(c.bbox.y0-1,base.y1+margin)) & page.rect
        forbidden=[o.bbox for o in analysis['valid'] if o is not c]+[fitz.Rect(r) for r in analysis['excluded']]+[r for j,r in initial.items() if j!=k]
        accepted=[];rejected=[]
        def safe(q):
            if not search.contains(q):return 'search_limit'
            if area(q)>area(base)*1.22:return 'area_limit'
            if any(area(q&r)>area(start&r)+.1 for r in forbidden):return 'neighbor_conflict'
            if any(q.y0<s['position']<q.y1 and not start.y0<s['position']<start.y1 for s in analysis['separators']):return 'separator'
        # Trace from a crossing segment, not arbitrary detached ink. Require terminal text.
        for i,(a,b,r) in enumerate(segments):
            if not search.contains(r) or start.contains(a)==start.contains(b):continue
            end=b if start.contains(a) else a
            queue=collections.deque([(end,[i],r)]); seen={i}; budget=64
            while queue and budget:
                budget-=1;point,chain,extent=queue.popleft()
                if len(chain)>=2:
                    nearby=[(t,tr) for t,tr in texts if search.contains(tr) and not start.contains(tr) and gap(tr,fitz.Rect(point.x-.1,point.y-.1,point.x+.1,point.y+.1))<=tol*2 and not any(area(tr&z)>0 for z in forbidden)]
                    for text,tr in nearby:
                        q=extent|tr;q=fitz.Rect(q.x0-pad,q.y0-pad,q.x1+pad,q.y1+pad)|box
                        if q==box:continue
                        reason=safe(q);rec={'chain':[list(segments[j][2]) for j in chain],'text':text,'candidate':list(q),'relationship':'endpoint_connected_text_candidate'}
                        if reason:rejected.append(dict(rec,reason=reason))
                        else:box=q;accepted.append(rec)
                if len(chain)>=5:continue
                for j,p in adjacent(point):
                    if j in seen:continue
                    aa,bb,rr=segments[j]
                    if not search.contains(rr):continue
                    other=bb if abs(aa-p)<=abs(bb-p) else aa
                    if start.contains(other):continue
                    seen.add(j);queue.append((other,chain+[j],extent|rr))
        d['phase2']={'accepted':accepted,'rejected':rejected,'phase1_bbox':list(start),'graph_segments':len(segments),'max_chain_segments':5,'status':'review_required'}
        d['refined_bbox']=list(box)
    keys=list(diag)
    rollback=set()
    for i,k in enumerate(keys):
        for j in keys[i+1:]:
            if area(fitz.Rect(diag[k]['refined_bbox'])&fitz.Rect(diag[j]['refined_bbox']))>area(initial[k]&initial[j])+.1:rollback.update((k,j))
    for k in rollback:
        diag[k]['refined_bbox']=list(initial[k]);diag[k]['phase2']['rollback']='simultaneous_overlap'
    return diag


# V18: conservative caption screening with an explicit review trail.
def screen_captions(page):
    """Structural support takes precedence over title vocabulary.

    Unsupported candidates retain the legacy conservative screening policy.
    Compare typography using height ratios (not absolute point sizes).
    """
    raw=extract_caption_candidates(page)
    view=re.compile(r'\b(?:ELEVATION|SECTION|DETAIL|PLAN|ISOMETRIC|AXONOMETRIC|PERSPECTIVE|COUNTERTOP)\b',re.I)
    negative=re.compile(r'^(?:GA\b|ISSUED FOR\b|SEE\b|REFER\b|[-–]|\d|[A-Z]{2}-\d)',re.I)
    lines=[(' '.join(s['text'] for s in l['spans']),fitz.Rect(l['bbox'])*page.rotation_matrix) for b in page.get_text('dict')['blocks'] for l in b.get('lines',[])]
    support_pattern=re.compile(r'ARCH\s*REF|\bSCALE\b|\bNTS\b|\d\s*/\s*\d.*=|\d\s*["\'].*=',re.I)
    supports=[]
    for c in raw:
        r=c.bbox; h=min(r.height,r.width) if abs(c.direction[0])<.75 else r.height
        supports.append([t for t,b in lines if r.y1-h*.35<=b.y0<=r.y1+h*1.6 and r.x0-h<=b.x0<=r.x1+h*2 and support_pattern.search(t)])
    anchors=[c for c,e in zip(raw,supports) if e]
    strong=[c for c in raw if view.search(c.title) and abs(c.direction[0])>.75 and not negative.match(c.title)]
    heights=[c.bbox.height for c in strong]; h=statistics.median(heights) if heights else 0
    records=[]; kept=[]
    for c,support in zip(raw,supports):
        semantic=c in strong
        style=any(.85<=c.bbox.height/max(1,s.bbox.height)<=1.18 for s in anchors)
        legacy_style=bool(h and .80*h<=c.bbox.height<=1.25*h)
        if support:
            reject=False; reason='local_scale_or_reference_support'
        elif anchors:
            reject=not (style and not negative.match(c.title) and (semantic or any(abs(c.bbox.y0-s.bbox.y0)<=max(c.bbox.height,s.bbox.height)*.5 for s in anchors)))
            reason='unsupported_candidate_rejected' if reject else 'supported_style_and_context'
        else:
            reject=bool(len(strong)>=2 and not semantic and not legacy_style) or bool(strong and not semantic and negative.match(c.title))
            if len(strong)>=3 and not semantic and not any(abs(c.bbox.y0-s.bbox.y0)<=h*.5 for s in strong):reject=True
            reason='legacy_fallback_rejected' if reject else 'legacy_fallback_review'
        records.append(dict(**c.to_json(),view_language=semantic,style_match=style if anchors else legacy_style,structural_support=support,decision_reason=reason,screened_out=reject))
        if not reject:kept.append(c)
    return kept,records

def extract_captions(page):return screen_captions(page)[0]

def export_crop(doc,idx,box,path):
    page=doc[idx]; box=fitz.Rect(box)&page.rect
    if box.is_empty:raise ValueError('Empty display crop')
    # PyMuPDF crop boxes use unrotated coordinates relative to the media top,
    # while extracted geometry uses the visible crop origin.
    local=box*page.derotation_matrix; origin=page.cropbox.tl
    absolute=local+(origin.x,origin.y,origin.x,origin.y)
    with fitz.open() as crop:
        crop.insert_pdf(doc,from_page=idx,to_page=idx)
        crop[0].set_cropbox(absolute)
        crop.save(path,garbage=4,deflate=True)
    return list(local),list(absolute)

def complete_caption_block(page, caption, captions):
    """Associate native-text metadata after geometry detection, in display points."""
    anchor=fitz.Rect(caption.bbox); box=fitz.Rect(anchor)
    h=max(1,anchor.height); mat=page.rotation_matrix
    pattern=re.compile(r"^(?:ARCH\.?\s*REF\.?\b|SCALE\b|N\.?T\.?S\.?\b|NOT TO SCALE\b|\d+\s*/\s*\d+.*=|\d+\s*[\"'].*=|\d+\s*:\s*\d+)",re.I)
    lines=[]; titles=[]
    for block in page.get_text('dict')['blocks']:
        for line in block.get('lines',[]):
            text=' '.join(t['text'].strip() for t in line['spans']).strip()
            rect=fitz.Rect(line['bbox'])*mat
            dx,dy=line.get('dir',(1,0))
            if abs(dx*mat.a+dy*mat.c)<.75:continue
            if text and text.casefold() in caption.title.casefold() and (rect & anchor).get_area()>.5*rect.get_area():titles.append(rect)
            if pattern.match(text):lines.append((text,rect))
    x=min((r.x0 for r in titles),default=anchor.x0)
    accepted=[]; bottom=anchor.y1
    for text,r in sorted(lines,key=lambda v:(v[1].y0,v[1].x0)):
        if r.y0<anchor.y0 or r.y0>bottom+1.25*h or r.y1>anchor.y1+4*h:continue
        if abs(r.x0-x)>1.5*h and abs(r.x0-anchor.x0)>1.5*h:continue
        if r.height>1.3*h:continue
        if any(other is not caption and ((r & other.bbox).get_area()>0 or (other.bbox.y0>=anchor.y1 and other.bbox.y0<=r.y1 and other.bbox.x0<r.x1 and other.bbox.x1>r.x0)) for other in captions):continue
        # Prefer the closest aligned caption, preventing adjacent metadata theft.
        if any(other is not caption and other.bbox.y0<=r.y0 and other.bbox.y1>=anchor.y1-h*.25 and other.bbox.x0-h<=r.x0<=other.bbox.x1+h and abs(r.y0-other.bbox.y1)<abs(r.y0-anchor.y1) for other in captions):continue
        box|=r; bottom=max(bottom,r.y1); accepted.append(dict(text=text,bbox_pt=list(r)))
    if accepted:
        pad=min(2,h*.12); box=fitz.Rect(box.x0,box.y0,box.x1,box.y1+pad)
        if any(other is not caption and (box & other.bbox).get_area()>0 for other in captions):box.y1=bottom
    return box & page.rect,accepted

def run(pdf,page_number,out,drawing=None,include_caption=False):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    with fitz.open(pdf) as doc:
        if not 1<=page_number<=len(doc):raise ValueError('Page out of range')
        page=doc[page_number-1];caps,screen=screen_captions(page);graph=build_layout_graph(page,caps);analysis=analyze_sheet_v16(page,caps,graph)
        (out/'caption_screening.json').write_text(json.dumps(screen,indent=2));(out/'layout_graph.json').write_text(json.dumps(graph,indent=2))
        diag=refine_phase2(page,analysis); results=[]
        scale=min(1,2000/page.rect.width);pix=page.get_pixmap(matrix=fitz.Matrix(scale,scale),alpha=False);im=Image.frombytes('RGB',(pix.width,pix.height),pix.samples);pen=ImageDraw.Draw(im)
        for i,c in enumerate(analysis['valid']):
            if drawing and c.number.casefold()!=drawing.split('/')[0].casefold():continue
            folder=out/(c.number if sum(x.number==c.number for x in analysis['valid'])==1 else f'{c.number}_{i+1}');folder.mkdir(exist_ok=True)
            r=dict(target=c.number+'/UNKNOWN',title=c.title,page_number=page_number,engine_version='V19.0',caption_bbox_pt=list(c.bbox),detection_status='review_required',export_status='not_attempted')
            try:
                proposals,layout=region_proposals_v16(page,caps,c,graph,analysis);base=next((q for n,q in proposals if n=='owned_ink_envelope'),proposals[0][1]);d=diag.get(id(c));box=fitz.Rect(d['refined_bbox']) if d else fitz.Rect(base)
                if include_caption:
                    caption_box,metadata=complete_caption_block(page,c,caps)
                    box|=caption_box
                    r.update(complete_caption_bbox_pt=list(caption_box),caption_metadata=metadata)
                box &= page.rect
                r.update(bbox_pt=list(box),baseline_bbox_pt=list(base),v17=d,layout=layout,boundary_source='v18_integrated_refinement',status='GEOMETRY_PROPOSAL_REVIEW_REQUIRED',page_rotation=page.rotation,include_caption=include_caption)
                single=Image.frombytes('RGB',(pix.width,pix.height),pix.samples);sp=ImageDraw.Draw(single)
                for painter in (pen,sp):
                    painter.rectangle([round(x*scale) for x in base],outline='#d00000',width=2);painter.rectangle([round(x*scale) for x in box],outline='#008800',width=2);painter.text((box.x0*scale,box.y0*scale),c.number,fill='#008800')
                single.save(folder/'overlay.png')
                try:
                    local,absolute=export_crop(doc,page_number-1,box,folder/'target_crop.pdf');r.update(bbox_unrotated_pt=local,cropbox_absolute_pt=absolute,export_status='completed')
                except Exception as e:r.update(export_status='failed',export_error=str(e))
            except Exception as e:r.update(detection_status='failed',error=str(e))
            (folder/'result.json').write_text(json.dumps(r,indent=2));results.append(r)
        # Report residual conflicts without blindly clipping legitimate content.
        for r in results:
            r['review_flags']=[]
            if 'bbox_pt' not in r:continue
            for other in results:
                if other is r or 'bbox_pt' not in other:continue
                overlap=area(fitz.Rect(r['bbox_pt']) & fitz.Rect(other['bbox_pt']))
                if overlap>.1:r['review_flags'].append({'type':'boundary_overlap','neighbor':other['target'],'area_pt2':overlap})
        for folder,r in zip([out/(c.number if sum(x.number==c.number for x in analysis['valid'])==1 else f'{c.number}_{i+1}') for i,c in enumerate(analysis['valid']) if not drawing or c.number.casefold()==drawing.split('/')[0].casefold()],results):
            (folder/'result.json').write_text(json.dumps(r,indent=2))
        im.save(out/'all_overlay.png');(out/'summary.json').write_text(json.dumps(results,indent=2));return results

if __name__=='__main__':
    p=argparse.ArgumentParser(description='V19 integrated drawing extraction');p.add_argument('pdf');p.add_argument('drawing',nargs='?');p.add_argument('--page',type=int,default=1);p.add_argument('--out',required=True);p.add_argument('--include-caption',action='store_true');a=p.parse_args();r=run(a.pdf,a.page,a.out,a.drawing,a.include_caption);print('Exported',sum(x['export_status']=='completed' for x in r),'of',len(r))
