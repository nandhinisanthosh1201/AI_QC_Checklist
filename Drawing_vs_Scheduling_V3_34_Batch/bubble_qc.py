"""Graphical reference QC.

V3.17 policy:
- PLAN / PLAN_SECTION callout bubbles are deterministic PASS/FAIL only.
- The printed target must exist and match the source role. Detailed plan
  callouts additionally require matching room/title evidence.
- Section-bubble direction remains outside this release and is not promoted
  into the strict callout result.
"""
from collections import Counter, defaultdict
import re
from section_validation import evaluate


def norm(x):
    return re.sub(r'\s+', '', str(x or '')).upper()


def _words(x):
    s = str(x or '').upper().replace('&', ' AND ')
    s = re.sub(r"[^A-Z0-9]+", ' ', s)
    return [w for w in s.split() if w]


def group_signature(title):
    """Return stable room/scope evidence from a drawing caption.

    Room numbers are strongest. Remaining title words are normalized after
    removing drawing-kind/direction words so PLAN - BREAK ROOM 217 and
    ELEVATION WEST - BREAK ROOM 217 share the same group.
    """
    words = _words(title)
    stop = {
        'PLAN','SECTION','BASE','SOFFIT','TALL','ELEVATION','ELEV','DETAIL','KEY',
        'NORTH','SOUTH','EAST','WEST','NORTHEAST','NORTHWEST','SOUTHEAST','SOUTHWEST',
        'LEFT','RIGHT','FRONT','REAR','REFLECTED','CEILING','ENLARGE','ENLARGED',
        'ARCH','REF','SIM','VIEW'
    }
    meaningful = [w for w in words if w not in stop]
    # Prefer likely room identifiers (numeric tokens such as 204, 252A, 209).
    room_ids = tuple(w for w in meaningful if re.fullmatch(r'(?:[A-Z]{1,3})?\d{2,5}[A-Z]?', w))
    names = tuple(w for w in meaningful if w not in room_ids)
    return {'room_ids': room_ids, 'names': names, 'raw': str(title or '')}


def same_group(source_title, target_title):
    a, b = group_signature(source_title), group_signature(target_title)
    ra,rb=set(a['room_ids']),set(b['room_ids'])
    if ra and rb:
        return (True,'GROUP_MATCH',a,b) if ra & rb else (False,'ROOM_NUMBER_MISMATCH',a,b)
    generic={'ROOM','AREA','RESTROOM','CABINET','AND','THE','OF','WALL','LEVEL'}
    sa,sb=set(a['names'])-generic,set(b['names'])-generic
    # Require containment of meaningful scope, not arbitrary shared words.
    if sa and sb and (sa<=sb or sb<=sa):
        return True,'GROUP_MATCH',a,b
    return False,'TITLE_GROUP_MISMATCH' if sa and sb else 'GROUP_NOT_ESTABLISHED',a,b


def view_role(view):
    if not view: return 'UNKNOWN'
    title = ' '.join(_words(view.get('view_title')))
    if re.search(r'\bKEY PLAN\b', title): return 'KEY_PLAN'
    if re.search(r'\b(?:OVERALL|FLOOR|LOCATION|LOCATOR) PLAN\b', title): return 'FLOOR_PLAN'
    return view.get('type', 'UNKNOWN')


def check_bubbles(data, audit=None, strict_geometry=True):
    audit = audit or {}
    if strict_geometry and not data.get('v318_geometry_verified'):
        raise ValueError('V3.18 requires original PDF geometry; use replay_bubbles.py --pdf')
    sheets = defaultdict(list)
    views = {}
    for p in data['pages']:
        if p.get('sheet_id'): sheets[norm(p['sheet_id'])].append(p)
        for v in p.get('views', []): views[v['id']] = v
    findings, excluded, coverage = [], [], []
    for p in data['pages']:
        if p.get('page_role') != 'DRAWING': continue
        eligible = [v for v in p.get('views', []) if v.get('type') in ('PLAN','PLAN_SECTION','ELEVATION')]
        count = 0
        for r in p.get('references', []):
            if r.get('v313_excluded') or not (r.get('v313_graphical_evidence') == 'NATIVE_BUBBLE' or r.get('reference_origin') == 'GRAPHICAL_BUBBLE'):
                excluded.append(dict(page=p['page'], reference=r.get('reference'), reason=r.get('v313_excluded','NO_GRAPHICAL_EVIDENCE'))); continue
            src = views.get(r.get('source_view'))
            types = {v['type'] for v in eligible}
            st = src.get('type') if src else None
            if not src and types and all(v.get('type') in types for v in p.get('views', [])):
                if types <= {'PLAN','PLAN_SECTION'}: st = 'PLAN'
                elif types == {'ELEVATION'}: st = 'ELEVATION'
            if st not in ('PLAN','PLAN_SECTION','ELEVATION','SECTION','DETAIL'):
                continue
            kind = r.get('v319_kind','UNCLASSIFIED') if strict_geometry else ('SECTION_BUBBLE' if st == 'ELEVATION' else 'CALLOUT_BUBBLE')
            if kind not in ('CALLOUT_BUBBLE','SECTION_BUBBLE','DETAIL_BUBBLE'):
                excluded.append(dict(page=p['page'],reference=r.get('reference'),reason='SYMBOL_UNCLASSIFIED'));continue
            target_sheet, target_view = norm(r.get('target_sheet')), norm(r.get('target_view'))
            target_pages = sheets.get(target_sheet, [])
            matches = [v for pg in target_pages for v in pg.get('views',[]) if norm(v.get('view_id')) == target_view]
            source_title = src.get('view_title','') if src else ''
            target_title = matches[0].get('view_title','') if len(matches)==1 else ''
            source_role = view_role(src) if src else st
            if kind=='DETAIL_BUBBLE' and source_role in ('FLOOR_PLAN','KEY_PLAN'): continue
            if strict_geometry and kind == 'CALLOUT_BUBBLE' and (source_role not in ('PLAN','PLAN_SECTION') or not r.get('v318_callout_geometry')):
                excluded.append(dict(page=p['page'],reference=r.get('reference'),reason='LOCATOR_OR_NOT_TRIANGLE_CALLOUT')); continue
            target_role = view_role(matches[0]) if len(matches)==1 else 'UNKNOWN'
            expected = {'ELEVATION'} if kind=='CALLOUT_BUBBLE' else {'SECTION','PLAN_SECTION'} if kind=='SECTION_BUBBLE' else set()
            direction = 'NOT_APPLICABLE' if kind == 'CALLOUT_BUBBLE' else 'UNVERIFIED'
            group = None
            section = {}

            if kind == 'CALLOUT_BUBBLE':
                # Strict V3.16: never REVIEW a detected graphical plan callout.
                status = 'FAIL'
                if not target_sheet or not target_view:
                    reason = 'INCOMPLETE_REFERENCE'
                elif not target_pages:
                    reason = 'TARGET_SHEET_NOT_FOUND'
                elif len(target_pages) > 1:
                    reason = 'AMBIGUOUS_TARGET_SHEET'
                elif not matches:
                    reason = 'TARGET_VIEW_NOT_FOUND'
                elif len(matches) > 1:
                    reason = 'AMBIGUOUS_TARGET_VIEW'
                elif target_role not in expected:
                    reason = 'TARGET_VIEW_TYPE_MISMATCH'
                elif source_role in ('FLOOR_PLAN','KEY_PLAN'):
                    status, reason = 'PASS', 'EXACT_LOCATOR_TARGET_MATCH'
                else:
                    ok, why, sg, tg = same_group(source_title, target_title)
                    group = dict(source=sg,target=tg)
                    if ok:
                        status, reason = 'PASS', 'EXACT_ELEVATION_GROUP_MATCH'
                    else:
                        reason = why
            elif kind=='DETAIL_BUBBLE':
                status='FAIL'
                if not target_sheet: reason='INCOMPLETE_REFERENCE'
                elif not target_pages: reason='TARGET_SHEET_NOT_FOUND'
                elif len(target_pages)>1: status,reason='REVIEW_REQUIRED','AMBIGUOUS_TARGET_SHEET'
                elif target_pages[0].get('v330_sheet_name'):
                    status,reason='PASS','DETAIL_SHEET_MATCH'; target_title=target_pages[0]['v330_sheet_name']
                else: status,reason='REVIEW_REQUIRED','DETAIL_SHEET_NAME_UNVERIFIED'
            else:
                # Section direction is deliberately unchanged/not part of the strict callout rule.
                status='FAIL'
                if not target_sheet or not target_view: reason='INCOMPLETE_REFERENCE'
                elif not target_pages: reason='TARGET_SHEET_NOT_FOUND'
                elif len(target_pages)>1: reason='AMBIGUOUS_TARGET_SHEET'
                elif not matches: reason='TARGET_VIEW_NOT_FOUND'
                elif len(matches)>1: reason='AMBIGUOUS_TARGET_VIEW'
                elif target_role not in expected: reason='TARGET_VIEW_TYPE_MISMATCH'
                else:
                    title_words=_words(target_title)
                    if 'SECTION' not in title_words: status,reason='FAIL','SECTION_TITLE_MISMATCH'
                    else: status,reason='PASS','SECTION_TITLE_MATCH'
                    section=dict(reference_validation=status,component_validation='NOT_APPLICABLE',direction_validation='NOT_APPLICABLE',component_evidence=target_title)

                if not section: section=dict(reference_validation='FAIL',component_validation='NOT_CHECKED',direction_validation='NOT_CHECKED')
                direction=section['direction_validation']

            f = dict(page=p['page'],sheet=p.get('sheet_id'),bbox=r.get('bbox'),kind=kind,category=kind,
                     code=r.get('reference'),status=status,reason=reason,source_view=r.get('source_view'),
                     source_type=st,source_title=source_title,target_sheet=target_sheet,target_view=target_view,
                     target_title=target_title,target_candidates=[v['id'] for v in matches],direction_status=direction,
                     reference_status='FAILED' if (section.get('reference_validation')=='FAIL' if section else status=='FAIL') else 'MATCHED',
                     group_evidence=group,source_role=source_role,target_role=target_role,expected_target_roles=sorted(expected),source_drawing_number=src.get('view_id') if src else None,cut_ratio=r.get('v319_cut_ratio'))
            f.update(section)
            # Preserve the independent geometry classification. A mismatch is
            # not permission to relabel the symbol from its destination.
            if status == 'FAIL':
                f['verification_focus'] = (
                    'SYMBOL_GEOMETRY_AND_TARGET_ROLE' if reason == 'TARGET_VIEW_TYPE_MISMATCH'
                    else 'SHEET_REGISTER_AND_PRINTED_REFERENCE' if reason == 'TARGET_SHEET_NOT_FOUND'
                    else 'VIEW_REGISTER_AND_PRINTED_REFERENCE' if reason == 'TARGET_VIEW_NOT_FOUND'
                    else 'SOURCE_AND_TARGET_CAPTIONS')
                f['engineering_confirmation'] = 'PENDING'
                f['geometry_evidence'] = dict(triangle=bool(r.get('v318_callout_geometry')), cutting_line_ratio=r.get('v319_cut_ratio'), classification=kind)
            findings.append(f); count += 1
        if eligible: coverage.append(dict(page=p['page'],sheet=p.get('sheet_id'),eligible_views=[v['id'] for v in eligible],checked_bubbles=count,coverage_status='NOT_VERIFIED'))
    callouts=[f for f in findings if f['kind']=='CALLOUT_BUBBLE']
    return dict(engine_version='V3_31',findings=findings,physical_findings=findings,
                summary=dict(Counter(f['status'] for f in findings)),
                callout_summary=dict(Counter(f['status'] for f in callouts)),
                by_check={k:dict(Counter(f['status'] for f in findings if f['kind']==k)) for k in ('CALLOUT_BUBBLE','SECTION_BUBBLE','DETAIL_BUBBLE')},
                excluded_references=excluded,coverage=coverage,
                limitations=['Strict PASS/FAIL applies to detected graphical PLAN/PLAN_SECTION callouts only.',
                             'Blank, raster or entirely missing markers are not exhaustively detected.',
                             'Section title validation is lexical; sheet names use index descriptions or positional title-block evidence.',
                             'Group matching uses extracted room numbers and normalized drawing-title words.'])
