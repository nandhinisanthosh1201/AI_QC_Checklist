"""Independent section checks. Only explicit engineer evidence can establish correspondence.
No inference of target direction from a room title or pointer alone.
"""
import hashlib,json

def case_id(page, ref, target):
    payload=[page,ref.get('source_view'),ref.get('reference'),ref.get('bbox'),target.get('id')]
    return hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()

def evaluate(page,ref,target,audit):
    key=case_id(page,ref,target)
    entry=audit.get('section_evidence',{}).get(key,{})
    result={'section_case_id':key,'reference_validation':'PASS','evidence_origin':'ENGINEER_AUDIT' if entry else 'NONE'}
    for axis in ('component','direction'):
        item=entry.get(axis,{})
        valid=isinstance(item,dict) and item.get('status') in ('PASS','FAIL') and isinstance(item.get('evidence'),str) and bool(item['evidence'].strip())
        result[axis+'_validation']=item['status'] if valid else 'REVIEW_REQUIRED'
        result[axis+'_evidence']=item['evidence'] if valid else None
    c,d=result['component_validation'],result['direction_validation']
    if 'FAIL' in (c,d): status='FAIL'; reason='SECTION_'+('COMPONENT_AND_DIRECTION' if c==d=='FAIL' else 'COMPONENT' if c=='FAIL' else 'DIRECTION')+'_MISMATCH'
    elif c==d=='PASS': status,reason='PASS','SECTION_ALL_CHECKS_VERIFIED'
    else: status='REVIEW_REQUIRED'; reason='SECTION_'+('COMPONENT_AND_DIRECTION' if c==d else 'COMPONENT' if c=='REVIEW_REQUIRED' else 'DIRECTION')+'_UNVERIFIED'
    return status,reason,result
