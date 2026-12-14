"""Import architectural or submittal PDFs into the CAD QC crop layout.

Usage: python import_pdfs.py --arch drawings.pdf --submittal package.pdf
"""
import argparse
import hashlib
import json
import re
from pathlib import Path

import pymupdf as fitz
from PIL import Image, ImageDraw

from sheet_understanding_v19 import (
    analyze_sheet_v16, build_layout_graph, complete_caption_block,
    export_crop, refine_phase2, region_proposals_v16, screen_captions,
)

ROOT = Path(__file__).resolve().parent
SHEET_ALPHA = re.compile(r'^[A-Z]{1,5}[.\-_]?\d{1,4}(?:[.\-_]\d{1,4})*[A-Z]?$', re.I)
SHEET_NUM = re.compile(r'^\d{1,3}\.\d{1,3}[A-Z]?$', re.I)
REF = re.compile(r'ARCH\s*REF\s*:\s*([^\s]+)', re.I)


def parse_pages(spec, total_pages):
    """Parse 1-based page ranges like '7-183' or '1,10-12' into sorted 0-based indices."""
    if not spec:
        return list(range(total_pages))
    indices = set()
    for part in spec.split(','):
        part = part.strip()
        if not part:
            continue
        if '-' in part:
            start_s, end_s = part.split('-', 1)
            start, end = int(start_s), int(end_s)
            if start < 1 or end < start or end > total_pages:
                raise ValueError(f'Page range {part!r} out of bounds for {total_pages}-page PDF')
            indices.update(range(start - 1, end))
        else:
            num = int(part)
            if num < 1 or num > total_pages:
                raise ValueError(f'Page {num} out of bounds for {total_pages}-page PDF')
            indices.add(num - 1)
    return sorted(indices)


def sheet_number(page):
    """Choose the sheet tag nearest the title block in display coordinates."""
    mat = page.rotation_matrix
    W, H = page.rect.width, page.rect.height
    corner_candidates = []
    fallback_candidates = []
    for word in page.get_text('words'):
        value = word[4].strip(' :;,').upper()
        is_alpha = bool(SHEET_ALPHA.fullmatch(value))
        is_num = bool(SHEET_NUM.fullmatch(value))
        if not (is_alpha or is_num):
            continue
        rect = fitz.Rect(word[:4]) * mat
        cx = (rect.x0 + rect.x1) / 2 / max(W, 1.0)
        cy = (rect.y0 + rect.y1) / 2 / max(H, 1.0)
        in_corner = (cx > 0.78 and cy > 0.72) or (cx < 0.20 and cy > 0.85)
        if in_corner:
            score = cy * 2.0 + (cx if cx > 0.5 else (1.0 - cx) * 0.8) + (0.5 if is_alpha else 0.3)
            corner_candidates.append((score, value))
        elif is_alpha and (cx > 0.55 or cy > 0.70):
            fallback_candidates.append((cx + cy, value))
    if corner_candidates:
        return max(corner_candidates)[1]
    if fallback_candidates:
        return max(fallback_candidates)[1]
    raise ValueError('No sheet number found in PDF text; check the title block')


def safe_name(value):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', value).strip(' .') or 'unnamed'


def file_hash(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def view_type(title):
    title = title.upper()
    for pattern, name in [
        (r'\bKEY\s+PLAN\b', 'Key Plan'),
        (r'\bPLAN\s+SECTION\b', 'Plan Section'),
        (r'\bELEVATION\b', 'Elevation'),
        (r'\bSECTION\b', 'Section'),
        (r'\bDETAIL\b', 'Detail'),
        (r'\bPLAN\b', 'Plan'),
        (r'\bISOMETRIC\b', 'Isometric'),
    ]:
        if re.search(pattern, title):
            return name
    return 'Other'


def new_overlay(page):
    """Same canvas V19 run() uses for all_overlay.png."""
    scale = min(1, 2000 / page.rect.width)
    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
    image = Image.frombytes('RGB', (pix.width, pix.height), pix.samples)
    return image, ImageDraw.Draw(image), scale


def mark(pen, scale, final, label, base=None):
    """RED = baseline geometry box, GREEN = final crop box (as in V19 run())."""
    if base is not None:
        pen.rectangle([round(v * scale) for v in base], outline='#d00000', width=2)
    pen.rectangle([round(v * scale) for v in final], outline='#008800', width=2)
    pen.text((final.x0 * scale, final.y0 * scale), str(label), fill='#008800')


def _find_key_plan_frame(page, title):
    mat = page.rotation_matrix
    frames = []
    for drawing in page.get_drawings():
        frame = fitz.Rect(drawing['rect']) * mat
        if (frame.x0 <= title.x0 <= frame.x1 and frame.y1 <= title.y0
                and frame.width >= title.width * 2
                and 0 <= title.y0 - frame.y1 <= max(80, page.rect.height * .08)):
            frames.append(frame)
    return min(frames, key=lambda rect: rect.get_area()) if frames else None



def cache_page_reads(page):
    """Speed-up: the view detector reads the same page's vector drawings and full-page text
    (get_drawings(), get_text('dict'/'words')) many times, once per caption. Read each of them
    once per page and reuse the result. Calls with any other arguments (clip=..., flags=...) are
    passed straight through. Detection logic and results are unchanged; callers only read the data."""
    get_drawings, get_text, memo = page.get_drawings, page.get_text, {}

    def drawings(*args, **kwargs):
        if args or kwargs:
            return get_drawings(*args, **kwargs)
        if 'drawings' not in memo:
            memo['drawings'] = get_drawings()
        return memo['drawings']

    def text(option='text', *args, **kwargs):
        if args or kwargs or option not in ('dict', 'words'):
            return get_text(option, *args, **kwargs)
        if option not in memo:
            memo[option] = get_text(option)
        return memo[option]

    page.get_drawings, page.get_text = drawings, text
    # page.rotation_matrix / derotation_matrix are recomputed by PyMuPDF on every access and the
    # detector reads them inside its per-line loops; the page rotation cannot change during analysis.
    page.__class__ = _page_with_fixed_rotation(type(page))
    return page


_FIXED_ROTATION_CLASSES = {}


def _page_with_fixed_rotation(cls):
    if cls not in _FIXED_ROTATION_CLASSES:
        class FixedRotationPage(cls):
            @property
            def rotation_matrix(self):
                if '_qc_rotation_matrix' not in self.__dict__:
                    self.__dict__['_qc_rotation_matrix'] = cls.rotation_matrix.fget(self)
                return self.__dict__['_qc_rotation_matrix']

            @property
            def derotation_matrix(self):
                if '_qc_derotation_matrix' not in self.__dict__:
                    self.__dict__['_qc_derotation_matrix'] = cls.derotation_matrix.fget(self)
                return self.__dict__['_qc_derotation_matrix']
        _FIXED_ROTATION_CLASSES[cls] = FixedRotationPage
    return _FIXED_ROTATION_CLASSES[cls]


def import_pdf(pdf, kind, root=ROOT, pages=None):
    pdf = Path(pdf).resolve()
    root = Path(root)
    pdf_name = safe_name(pdf.stem)
    digest = file_hash(pdf)
    manifest_path = root / 'crop' / '.import_manifest.json'
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    key = f'{kind}:{digest}'
    if key in manifest and manifest[key].get('crop_format') == 'vector_pdf_v2' and not pages:
        print(f'Skipped duplicate {kind} PDF: {pdf.name}')
        return {'skipped': True, 'sheets': [], 'views': 0}

    crop_kind = 'arch_crop' if kind == 'arch' else 'submittal_crop'
    crop_base = root / 'crop' / crop_kind / pdf_name
    meta_base = root / 'meta_data_json' / pdf_name
    written = []
    sheets = []
    skipped_pages = []
    skipped_views = []
    total = 0
    try:
        with fitz.open(pdf) as doc:
            page_indices = parse_pages(pages, len(doc))
            for idx in page_indices:
                page = cache_page_reads(doc[idx])
                page_no = idx + 1
                captions, screen_records = screen_captions(page)
                has_supported_views = any(
                    not r['screened_out'] and r['structural_support']
                    for r in screen_records
                )
                key_titles = page.search_for('KEY PLAN')
                has_key_plan_frame = bool(key_titles and _find_key_plan_frame(page, key_titles[0]))
                if not has_supported_views and not has_key_plan_frame:
                    print(f'Skipped page {page_no}: no supported drawing views detected')
                    skipped_pages.append(page_no)
                    continue
                try:
                    sheet = safe_name(sheet_number(page))
                except ValueError:
                    print(f'Skipped page {page_no}: no sheet number found in title block')
                    skipped_pages.append(page_no)
                    continue
                if sheet in sheets:
                    suffix = 2
                    while f'{sheet}_p{page_no}' in sheets if suffix == 2 else f'{sheet}_p{page_no}_{suffix}' in sheets:
                        suffix += 1
                    sheet = f'{sheet}_p{page_no}' if suffix == 2 else f'{sheet}_p{page_no}_{suffix}'
                    print(f'Warning: duplicate sheet tag on page {page_no}; using {sheet}')
                sheets.append(sheet)
                crop_dir = crop_base / sheet
                crop_dir.mkdir(parents=True, exist_ok=True)
                graph = build_layout_graph(page, captions)
                analysis = analyze_sheet_v16(page, captions, graph)
                refined = refine_phase2(page, analysis)
                metadata = []
                used = set()
                overlay, pen, scale = new_overlay(page)
                # Key plans often have an unnumbered title, so V19's numbered
                # caption detector does not return them. Use the enclosing frame.
                if key_titles and not any(re.search(r'\bKEY\s+PLAN\b', c.title, re.I) for c in analysis['valid']):
                    title = key_titles[0]
                    frame = _find_key_plan_frame(page, title)
                    if frame is not None:
                        box = fitz.Rect(frame.x0 - 8, frame.y0 - 8, frame.x1 + 8, title.y1 + 24) & page.rect
                        name = f'{sheet}_KP.pdf'
                        target = crop_dir / name
                        export_crop(doc, idx, box, target)
                        written.append(target)
                        mark(pen, scale, box, 'KP')
                        used.add('KP')
                        total += 1
                        if kind == 'submittal':
                            text = page.get_text(clip=fitz.Rect(title.x0 - 45, title.y1, title.x1 + 200, title.y1 + 50))
                            match = REF.search(text)
                            metadata.append({
                                'view_name': 'KEY PLAN',
                                'arch_ref': match.group(1).strip('.,;') if match else 'NA',
                                'view_type': 'Key Plan',
                                'source_file': (Path('crop') / crop_kind / pdf_name / sheet / name).as_posix(),
                            })
                for caption in analysis['valid']:
                    try:
                        proposals, _ = region_proposals_v16(page, captions, caption, graph, analysis)
                    except ValueError as exc:
                        # v19 run() also treats this as detection_status='failed' for that view only.
                        print(f'Warning: page {page_no} ({sheet}) view {caption.number!r} '
                              f'"{caption.title}" skipped: {exc}')
                        skipped_views.append({'page': page_no, 'sheet': sheet,
                                              'view': caption.number, 'title': caption.title,
                                              'reason': str(exc)})
                        continue
                    baseline = next((box for label, box in proposals if label == 'owned_ink_envelope'), proposals[0][1])
                    detail = refined.get(id(caption))
                    box = fitz.Rect(detail['refined_bbox'] if detail else baseline)
                    caption_box, lines = complete_caption_block(page, caption, captions)
                    box |= caption_box  # include own title/scale/ARCH REF line
                    # Do not swallow a neighbouring view's caption above this view.
                    for other in captions:
                        if other is caption:
                            continue
                        ob = fitz.Rect(other.bbox)
                        overlaps_x = ob.x0 < box.x1 and ob.x1 > box.x0
                        if overlaps_x and ob.y1 <= caption.bbox.y0 and ob.y1 > box.y0:
                            box.y0 = ob.y1 + 2
                    box &= page.rect
                    if box.is_empty:
                        print(f'Warning: empty crop for {sheet} view {caption.number} on page {page_no}; skipping view')
                        continue
                    base_number = 'KP' if re.search(r'\bKEY\s+PLAN\b', caption.title, re.I) else safe_name(caption.number)
                    number = base_number
                    if number in used:
                        dup_idx = 2
                        while f'{base_number}_{dup_idx}' in used:
                            dup_idx += 1
                        number = f'{base_number}_{dup_idx}'
                        print(f'Warning: duplicate view number {base_number} on {sheet} (page {page_no}); saved as {number}')
                    mark(pen, scale, box, number, base=fitz.Rect(baseline))
                    used.add(number)
                    name = f'{sheet}_{number}.pdf'
                    target = crop_dir / name
                    # The detector's box is in displayed page coordinates.
                    # export_crop converts it to the PDF's unrotated cropbox.
                    export_crop(doc, idx, box, target)
                    written.append(target)
                    total += 1
                    if kind == 'submittal':
                        match = next((REF.search(item['text']) for item in lines if REF.search(item['text'])), None)
                        arch_ref = match.group(1).strip('.,;') if match else 'NA'
                        metadata.append({
                            'view_name': caption.title,
                            'arch_ref': arch_ref,
                            'view_type': view_type(caption.title),
                            'source_file': (Path('crop') / crop_kind / pdf_name / sheet / name).as_posix(),
                        })
                overlay_dir = crop_dir / 'overlay'
                overlay_dir.mkdir(exist_ok=True)
                overlay_path = overlay_dir / f'{sheet}_all_overlay.png'
                overlay.save(overlay_path)
                written.append(overlay_path)
                if kind == 'submittal':
                    meta_dir = meta_base / sheet
                    meta_dir.mkdir(parents=True, exist_ok=True)
                    meta_path = meta_dir / f'{sheet}.json'
                    meta_path.write_text(json.dumps(metadata, indent=2) + '\n', encoding='utf-8')
                    written.append(meta_path)
        if not total:
            raise ValueError(f'No views detected in {pdf.name}; duplicate record was not saved')
        if not pages:
            manifest[key] = {'pdf_name': pdf_name, 'sheets': sheets, 'views': total,
                             'crop_format': 'vector_pdf_v2'}
            manifest_path.parent.mkdir(parents=True, exist_ok=True)
            manifest_path.write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
        return {'skipped': False, 'sheets': sheets, 'views': total, 'skipped_pages': skipped_pages, 'skipped_views': skipped_views}
    except Exception:
        for path in written:
            path.unlink(missing_ok=True)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--arch', type=Path, action='append', default=[], help='Architectural PDF; repeat for multiple files')
    parser.add_argument('--submittal', type=Path, action='append', default=[], help='Submittal PDF; repeat for multiple files')
    parser.add_argument('--pages', default=None, help='1-based page numbers/ranges, e.g. 7-183 or 1,10-12')
    args = parser.parse_args()
    if not args.arch and not args.submittal:
        parser.error('Provide at least one --arch or --submittal PDF')
    for kind, files in [('arch', args.arch), ('submittal', args.submittal)]:
        for pdf in files:
            result = import_pdf(pdf, kind, pages=args.pages)
            print(f'{kind}: {pdf.name}: {result}')


if __name__ == '__main__':
    main()
