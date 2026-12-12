"""Console-only reporting for strict callout reference failures."""
from collections import Counter

REASONS = {
    'INCOMPLETE_REFERENCE': 'Incomplete sheet or drawing number',
    'TARGET_SHEET_NOT_FOUND': 'Referenced sheet is missing',
    'TARGET_VIEW_NOT_FOUND': 'Referenced drawing is missing on the target sheet',
    'AMBIGUOUS_TARGET_SHEET': 'Referenced sheet identity is ambiguous',
    'AMBIGUOUS_TARGET_VIEW': 'Referenced drawing identity is ambiguous',
    'TARGET_VIEW_TYPE_MISMATCH': 'Referenced drawing type does not match source context',
    'ROOM_NUMBER_MISMATCH': 'Referenced elevation belongs to a different room number',
    'TITLE_GROUP_MISMATCH': 'Referenced elevation belongs to a different title/room group',
    'GROUP_NOT_ESTABLISHED': 'Source and target do not establish the same room/title group',
}

def report_bubbles(report, project=None):
    callouts=[f for f in report['findings'] if f['kind']=='CALLOUT_BUBBLE']
    issues=[f for f in report['findings'] if f['status']=='FAIL']
    issues.sort(key=lambda f:(f['page'],str(f.get('code'))))
    counts=Counter(f['status'] for f in callouts)
    print('\n'+'='*78)
    print('V3.29 BUBBLE REFERENCE CHECK')
    if project: print('Project:',project)
    print('Graphical callouts checked:',len(callouts))
    print('PASS:',counts['PASS'])
    print('FAIL:',counts['FAIL'])
    print('By type:',report['by_check'])
    sections=[f for f in report['findings'] if f['kind']=='SECTION_BUBBLE']
    for axis in ('reference','component'):
        print('Section '+axis+':',dict(Counter(f.get(axis+'_validation','NOT_CHECKED') for f in sections)))
    if not any(f['kind']=='CALLOUT_BUBBLE' for f in issues): print('No incorrect callout references detected among checked graphical callouts.')
    for i,f in enumerate(issues,1):
        print(f"\n[{i:03d}] FAIL | {f['kind']}")
        print(f"  PDF page     : {f['page']}")
        print(f"  Source sheet : {f.get('sheet') or '-'}")
        print(f"  Source view  : {f.get('source_view') or '-'}")
        print(f"  Source number: {f.get('source_drawing_number') or '-'}")
        print(f"  Source title : {f.get('source_title') or '-'}")
        print(f"  Bubble       : {f.get('code') or '-'}")
        print(f"  Target sheet : {f.get('target_sheet') or '-'}")
        print(f"  Target view  : {f.get('target_view') or '-'}")
        print(f"  Target title : {f.get('target_title') or '-'}")
        print(f"  Expected type: {', '.join(f.get('expected_target_roles', []))}")
        print(f"  Actual type  : {f.get('target_role', 'UNKNOWN')}")
        print(f"  Reason       : {REASONS.get(f['reason'],f['reason'])}")
        print(f"  Reason code  : {f['reason']}")
    print('\nOnly detected graphical plan/plan-section callouts are included in this strict check.')
    print('='*78,flush=True)
    return counts
