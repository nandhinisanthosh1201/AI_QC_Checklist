"""Bidirectional QC. Local unused tags use automated secondary-group evidence; other decisions retain audit policy."""
from collections import defaultdict,Counter
import re
from phase2_drawing_extractor import norm
from relationship_recovery import recover, locator
from generalization import filter_candidates, scope_uncertain as uncertain_scope, physical_findings

def category(c):
    if c in ('MATERIAL','MATERIALS','FINISH','FINISHES'):return 'MATERIALS'
    if c=='HARDWARE':return c

def _validate_v313(data,audit=None):
    from generalization_v311 import sanitize
    sanitize(data)
    filter_candidates(data)
    from generalization_v312 import refine_relationships, relevant_compact_warning, parent_schedule_consensus
    refine_relationships(data,locator)
    recover(data)
    from generalization_v313 import prepare_pages, recover_sheet_sources, schedule_optional, expand_single_parent_sheet_groups
    prepare_pages(data)
    recover_sheet_sources(data,locator)
    audit=audit or {}; pages={p['page']:p for p in data['pages']}; routing=data['routing']; method=routing['suggested_method']; findings=[]
    views={v['id']:v for p in pages.values() for v in p['views']}; vp={v['id']:p['page'] for p in pages.values() for v in p['views']}
    adj=defaultdict(set); unresolved=[]
    for p in pages.values():
        for r in p['references']:
            targets=r.get('target_candidates',[]); src=r.get('source_view')
            if r.get('v313_excluded') or r.get('validation_excluded') or r.get('reference_type')=='EXTERNAL_DESCRIPTIVE_NOTE' or (src in views and locator(views[src])):continue
            if re.match(r'^KP\d*/',r['reference'],re.I) or (src in views and re.search(r'^(?:KEY PLAN|OVERALL FLOOR PLAN)',views[src].get('view_title',''),re.I)):continue
            if not targets and (r.get('reference_type')=='ARCHITECTURAL' or re.fullmatch(r'\d+/A\d+(?:[.][A-Z0-9]+)+',r['reference'],re.I)):continue
            if src in views and len(targets)==1 and targets[0] in views and src!=targets[0] and views[targets[0]]['type'] in ('SECTION','DETAIL','PLAN_SECTION','PLAN') and not re.match(r'^(?:KEY PLAN|OVERALL FLOOR PLAN|FLOOR PLAN)',views[targets[0]].get('view_title',''),re.I):
                adj[src].add(targets[0])
            elif src in views and len(targets)==1 and targets[0] in views and views[src]['type'] in ('PLAN','PLAN_SECTION') and views[targets[0]]['type']=='ELEVATION' and not views[src].get('view_title','').upper().startswith('KEY PLAN'):
                adj[targets[0]].add(src)
            elif src not in views or len(targets)!=1 or targets[0] not in views:unresolved.append(dict(page=p['page'],source_view=src,reference=r['reference'],bbox=r['bbox']))
    parents=defaultdict(set); descendants={}
    for v in views:
        if views[v]['type']!='ELEVATION':continue
        seen=set(); stack=[v]
        while stack:
            k=stack.pop()
            if k in seen:continue
            seen.add(k);parents[k].add(v);stack.extend(adj[k]-seen)
        descendants[v]=seen
    data["v313_sheet_parent_recovery"]=expand_single_parent_sheet_groups(pages,views,vp,parents,descendants,adj,locator)
    def has_unresolved(view_ids, page_ids):
        return any(u['source_view'] in view_ids or (u['source_view'] not in views and u['page'] in page_ids) for u in unresolved)
    schedules=defaultdict(list); excluded=set()
    for p in pages.values():
        for t in p['tables']:
            cat=category(t['category'])
            for r in t['rows']:
                if not r.get('label'):continue
                if not cat:
                    if 'BY OTHERS' in str(t).upper():excluded.add(norm(r['label']))
                    continue
                schedules[p['page']].append(dict(code=norm(r['label']),category=cat,bbox=r.get('label_bbox'),description=r.get('description',''),scope=r.get('scope','UNSPECIFIED'),applicability=r.get('applicability_evidence',[]),source=t.get('source','PHASE1B3')))
    # Freeze the schedule index after extraction; absent pages are read-only misses.
    schedules=dict(schedules)
    common=set(routing['common_candidate_pages']); local=set(routing['local_pages']); complete=bool(audit.get('drawing_set_complete')); reliable=set(audit.get('verified_extraction_pages',[])); scope=set(audit.get('verified_scope_pages',[])); relationships=set(audit.get('verified_relationship_pages',[])); routing_ok=bool(audit.get('routing_confirmed')) and method in ('COMMON_SCHEDULE','GROUP_BASED')
    def trusted(ps,relation=False):
        return routing_ok and bool(ps) and ps<=reliable and ps<=scope and (not relation or ps<=relationships)
    def relevant_warnings(pp,cat):
        compact=any(t.get('source')=='LEGACY_COMPACT' and t.get('rows') and category(t['category'])==cat for t in pp['tables'])
        for w in pp.get('warnings',[]):
            if schedule_optional(pp) and w.startswith('Possible compact schedule'):continue
            upper=w.upper()
            if any(x in upper for x in ('PLUMBING','EQUIPMENT','ACCESSORIES','APPLIANCES')):continue
            if cat=='HARDWARE' and any(x in upper for x in ('MATERIAL','FINISH')) and 'HARDWARE' not in upper:continue
            if cat=='MATERIALS' and 'HARDWARE' in upper and not any(x in upper for x in ('MATERIAL','FINISH')):continue
            if w.startswith('Possible compact schedule') and (not relevant_compact_warning(pp) or compact or (not pp.get('tables') and not pp.get('legacy_schedule_hints') and pp.get('views') and all(v['type'] in ('SECTION','DETAIL') for v in pp['views']) and pp.get('schedule_heading_evidence') is False)):continue
            yield w
    def keys(ps):return {(r['category'],r['code']) for n in ps for r in schedules.get(n,[])}
    def applicable_roots(v,n):
        # Every resolved relationship is preserved. Do not infer exclusion from
        # a numeric module prefix or schedule overlap.
        return parents.get(v,set())
    def emit(n,c,cat,bbox,status,kind,reason,**kw):findings.append(dict(page=n,sheet=pages[n]['sheet_id'],code=c,category=cat,bbox=bbox,status=status,kind=kind,reason=reason,**kw))
    def row_signature(r):
        def description(r):
            text=' '.join(r['description'].upper().split())
            # Compact tables sometimes include the standalone QTY placeholder X.
            return re.sub(r'^X\s+','',text) if r['category']=='HARDWARE' else text
        return (r['category'],r['code'],description(r),str(r['scope']),str(r['applicability']))
    def schedule_signature(n):
        return frozenset(row_signature(r) for r in schedules.get(n,[]))
    fallback={r:parent_schedule_consensus(r,pages,views,vp,adj,parents,schedules,row_signature,local) for r in descendants} if method=='GROUP_BASED' else {}
    fallback={r:m for r,m in fallback.items() if m}
    # Consensus supplies positive evidence only; it cannot certify an absent tag.
    def governing_pages(root,k):
        return fallback.get(root,{}).get(k,{vp[root]})
    all_tags=[]; uncertain_shapes=[]
    for p in pages.values():
        n=p['page']
        if p.get('page_role')!='DRAWING':continue
        for t in p['candidates']:
            contexts=applicable_roots(t.get('view_id'),n) if method=='GROUP_BASED' else set()
            for parent_context in ([{r} for r in sorted(contexts)] if contexts else [set()]):
                c=t['tag'];cat=t['category'];k=(cat,c); v=t.get('view_id'); roots=parent_context; primary={vp[r] for r in roots}; linked_views=set().union(*(descendants[r] for r in roots)) if roots else set(); linked_pages={vp[d] for d in linked_views}; related=(linked_pages & local)|{vp[r] for r in applicable_roots(v,n)}
                if method=='COMMON_SCHEDULE':primary=common;related=set()
                fallback_used=bool(roots and any(k in fallback.get(r,{}) for r in roots))
                if fallback_used:primary=set().union(*(governing_pages(r,k) for r in roots))
                context=primary|{n}; match=k in keys(primary); other=k in keys((related|common)-primary); ambiguous=(not roots or not primary or (len(primary)>1 and not all(k in keys({sn}) for sn in primary))) and method=='GROUP_BASED'; scope_uncertain=c in excluded or any(uncertain_scope(r) for sn in primary for r in schedules.get(sn, []) if (r['category'],r['code'])==k)
                ok=trusted(context,method=='GROUP_BASED') and not ambiguous and not scope_uncertain
                positive_ok = (method=='COMMON_SCHEDULE' and routing.get('method')=='COMMON_SCHEDULE' and not routing.get('uncertain') and p['page_role']=='DRAWING' and not scope_uncertain and not p.get('warnings') and all(not pages[sn].get('warnings') for sn in primary))
                direct_ok = (method=='GROUP_BASED' and v in views and views[v]['type']=='ELEVATION' and primary=={n} and all(vv['type']=='ELEVATION' for vv in p['views']) and not scope_uncertain and any(r['bbox'] and (r['category'],r['code'])==k for r in schedules.get(n, [])) and all('Possible compact schedule' in w for w in p.get('warnings',[])))
                if t.get('shape_match') in ('SHAPE_MISMATCH','AMBIGUOUS_SHAPE','SHAPE_UNVERIFIED'):
                    status,reason='REVIEW_REQUIRED','Schedule-derived shape mismatch, ambiguity or unverified enclosure'
                    uncertain_shapes.append((n,v,k))
                elif not match and c in data.get('explicit_placeholder_evidence',{}):status,reason='REVIEW_REQUIRED','Explicit unresolved placeholder documented in project notes'
                elif match and (ok or positive_ok or direct_ok or (method=='GROUP_BASED' and roots and not ambiguous and not scope_uncertain)):status,reason='PASS','Matches applicable schedule' 
                elif other and not match:status,reason='REVIEW_REQUIRED','Found on another related or common schedule, missing from this parent schedule'
                elif method=='GROUP_BASED' and (not primary or not all(schedules.get(sn) for sn in primary)):
                    status,reason='REVIEW_REQUIRED','Parent schedule missing or not extracted'
                elif method=='GROUP_BASED' and not match and roots and primary and all(sn in local and any(r['category']==cat for r in schedules.get(sn, [])) for sn in primary) and not scope_uncertain and not has_unresolved(linked_views,linked_pages) and not any(cc==c for ct,cc in keys(primary|related|common)) and not any(w for sn in primary|({n} & local) for w in relevant_warnings(pages[sn],cat)) and not routing.get('input_incomplete',False) and t.get('shape_match')=='LEARNED_MATCH':
                    status,reason='FAIL','Absent from applicable and relevant schedules (automated local verification)'
                elif any(cc==c and ct!=cat for ct,cc in keys(primary|related|common)) or not ok or not complete or not trusted((linked_pages|context|common) if method=='GROUP_BASED' else context,method=='GROUP_BASED') or (method=='GROUP_BASED' and has_unresolved(linked_views,linked_pages)):status,reason='REVIEW_REQUIRED','Extraction, routing, scope, relationship or completeness not verified'
                elif match:status,reason='PASS','Matches applicable schedule'
                else:status,reason='FAIL','Absent from applicable and relevant schedules'
                emit(n,c,cat,t['shape_bbox'],status,'MATCH' if status=='PASS' else 'UNSCHEDULED_TAG' if status=='FAIL' else 'DRAWING_REVIEW',reason,applicable_pages=sorted(primary),other_matching_pages=sorted(sn for sn in (related|common)-primary if k in keys({sn})),shape_match=t.get('shape_match'),shape_score=t.get('shape_score'),schedule_evidence='RELATED_SCHEDULE_ROW_CONSENSUS' if fallback_used else 'PARENT_OR_COMMON',placeholder_evidence=data.get('explicit_placeholder_evidence',{}).get(c,[]) if not match else [],review_reason_codes=([x for x,flag in [('DOCUMENTED_PLACEHOLDER',not match and c in data.get('explicit_placeholder_evidence',{})),('SHAPE_UNCERTAIN',t.get('shape_match') in ('SHAPE_MISMATCH','AMBIGUOUS_SHAPE','SHAPE_UNVERIFIED')),('NO_PARENT_ELEVATION',method=='GROUP_BASED' and not roots),('PARENT_SCHEDULE_NOT_EXTRACTED',method=='GROUP_BASED' and bool(roots) and not all(schedules.get(sn) for sn in primary)),('MISSING_FROM_THIS_PARENT',method=='GROUP_BASED' and bool(roots) and not match),('ALTERNATE_SCHEDULE_MATCH',other and not match),('SCOPE_UNCERTAIN',scope_uncertain),('UNRESOLVED_CALLOUT',method=='GROUP_BASED' and has_unresolved(linked_views,linked_pages)),('RELEVANT_EXTRACTION_WARNING',any(list(relevant_warnings(pages[sn],cat)) for sn in linked_pages|context)),('CATEGORY_MISMATCH',any(cc==c and ct!=cat for ct,cc in keys(primary|related|common)))] if flag] if status=='REVIEW_REQUIRED' else []),parent_elevation_ids=sorted(roots) if method=='GROUP_BASED' else [],view_id=v,related_view_ids=sorted(linked_views) if method=='GROUP_BASED' else [],related_pages=sorted(linked_pages) if method=='GROUP_BASED' else sorted(primary))
                if t.get('shape_match') not in ('SHAPE_MISMATCH','AMBIGUOUS_SHAPE','SHAPE_UNVERIFIED'):all_tags.append((n,v,k,status,primary))
    # A schedule on an elevation sheet governs only its own parent elevations.
    # A repeated schedule on a child sheet inherits only from connected parents
    # with identical code sets and descriptions. No propagation via shared children.
    schedule_roots={}; child_links={}
    if method=='GROUP_BASED':
        for n in list(schedules):
            if n in common:continue
            own={r for r in descendants if vp[r]==n}
            linked={r for r,ds in descendants.items() if any(vp[d]==n and r in applicable_roots(d,n) for d in ds)}
            child_links[n]=linked if not own else set()
            schedule_roots[n]=own or {r for r in linked if schedule_signature(n)==schedule_signature(vp[r])}
    # Identical repeated schedules can be pooled only with actual shared local
    # PLAN/PLAN_SECTION evidence. Shared standard sections/details do not merge
    # independent schedule scopes. Equal contents alone are not enough.
    scope_links=defaultdict(set)
    for n,rs in schedule_roots.items():
        if any(views[d]['type'] in ('PLAN','PLAN_SECTION') and vp[d]==n and len(parents[d]&rs)>1 for r in rs for d in descendants[r]):
            for r in rs:
                scope_links[r].update(q for q in rs if schedule_signature(vp[q])==schedule_signature(vp[r]))
    for n,rs in schedule_roots.items():
        expanded=set(rs); pending=list(rs)
        while pending:
            r=pending.pop()
            for q in scope_links[r]-expanded:
                expanded.add(q);pending.append(q)
        schedule_roots[n]=expanded
    governing={r:{vp[r]} for r in descendants}
    for n,rs in schedule_roots.items():
        for r in rs:governing[r].add(n)
    for n,rows in schedules.items():
        if n in common and method=='GROUP_BASED':continue # master list is not a local usage requirement
        if method=='COMMON_SCHEDULE':rel={p for p in pages if pages[p]['page_role']=='DRAWING'}; allowed_views=None
        else:
            roots=sorted(schedule_roots.get(n,set()));allowed_views=set().union(*(descendants[v] for v in roots)) if roots else set(); allowed_views={v for v in allowed_views if any(r in roots for r in applicable_roots(v,vp[v]))};rel={vp[v] for v in allowed_views}|{n}
        base_roots=roots if method=='GROUP_BASED' else []
        for r in rows:
            row_conflict=False; shared_row_recovery=False
            if method=='GROUP_BASED':
                roots=list(base_roots)
                if not roots and child_links.get(n):
                    linked=child_links[n]
                    recovered_roots={root for root in linked if n in fallback.get(root,{}).get((r['category'],r['code']),set())}
                    if recovered_roots and recovered_roots==linked:roots=sorted(recovered_roots)
                    # Do not silently assign a differing row to one of several parents.
                    if not roots:
                        if all(row_signature(r) in schedule_signature(vp[root]) for root in linked):
                            roots=sorted(linked);shared_row_recovery=len(linked)>1
                        else:row_conflict=True
                allowed_views=set().union(*(descendants[v] for v in roots)) if roots else set()
                rel={vp[v] for v in allowed_views}|{n}
            k=(r['category'],r['code']); used=any(kk==k and status=='PASS' and n in primary for _,v,kk,status,primary in all_tags); possible=any(kk==k and (pn in rel if allowed_views is None else (v in allowed_views or (v not in views and pn in rel))) for pn,v,kk,status,primary in all_tags)
            ok=complete and trusted(rel|{n},method=='GROUP_BASED') and (method=='COMMON_SCHEDULE' or bool(allowed_views)) and not uncertain_scope(r) and (not any(u['page'] in rel for u in unresolved) if method=='COMMON_SCHEDULE' else not has_unresolved(allowed_views,rel))
            shape_uncertain=any(kk==k and (pn in rel if allowed_views is None else (v in allowed_views or (v not in views and pn in rel))) for pn,v,kk in uncertain_shapes)
            possible=possible or shape_uncertain
            uncertainty=['Potential usage with unverified tag shape'] if shape_uncertain else []
            if method=='GROUP_BASED':
                used=any(kk==k and v in allowed_views and status=='PASS' and any(bool(governing_pages(root,k)&primary) for root in roots) for pn,v,kk,status,primary in all_tags)
                orphan=any(kk==k and pn in rel and (pn==n or (pn in local and k in keys({pn}))) and not parents.get(v) for pn,v,kk,_,_ in all_tags) or any(kk==k and pn in rel and (pn==n or (pn in local and k in keys({pn}))) and not parents.get(v) for pn,v,kk in uncertain_shapes)
                if orphan:possible=True;uncertainty.append('Matching tag on related sheet has unresolved view ownership')
                if routing.get('input_incomplete',False):uncertainty.append('Drawing set incomplete')
                if shared_row_recovery:uncertainty.append('Shared child row definitions agree; positive usage only until scope verified')
                if any(k in fallback.get(root,{}) for root in roots):uncertainty.append('Related schedule consensus is positive evidence only; absence not established')
                if row_conflict:uncertainty.append('Child schedule row differs from applicable parent schedule or parent scope ambiguous')
                if not allowed_views:
                    uncertainty.append('No confirmed parent schedule applicability for this sheet; possible differing local schedule or unresolved relationship')
                if has_unresolved(allowed_views,rel):uncertainty.append('Unresolved related callout')
                if uncertain_scope(r):uncertainty.append('Schedule scope uncertain')
                # Missing markup coordinates are reported by markup engine, not QC decision.
                for pn in sorted(rel):
                    pp=pages[pn]
                    compact=any(t.get('source')=='LEGACY_COMPACT' and t.get('rows') and category(t['category'])==r['category'] for t in pp['tables'])
                    if not schedule_optional(pp) and pp.get('legacy_schedule_hints') and not compact and not any(x['category']==r['category'] for x in schedules.get(pn, [])):uncertainty.append(f'Page {pn}: applicable schedule hint unresolved')
                    for w in relevant_warnings(pp,r['category']):uncertainty.append(f'Page {pn}: {w}')
                if any(kk[1]==k[1] and kk[0]!=k[0] and (v in allowed_views or (v not in views and pn in rel)) for pn,v,kk,_,_ in all_tags):uncertainty.append('Possible category mismatch')
                if used:st,reason='PASS','Used in applicable drawings'
                elif possible or uncertainty:st,reason='REVIEW_REQUIRED','Possible usage or actual extraction, scope or relationship uncertainty'
                else:st,reason='FAIL','Not used in applicable secondary grouped drawings (no manual audit required)'
            else:
                if used:st,reason='PASS','Used in applicable drawings'
                elif possible or not ok:st,reason='REVIEW_REQUIRED','Possible usage or incomplete extraction, scope or relationships'
                else:st,reason='FAIL','Not used in applicable drawings'
            emit(n,r['code'],r['category'],r['bbox'],st,'MATCH' if st=='PASS' else 'UNUSED_TAG' if st=='FAIL' else 'SCHEDULE_REVIEW',reason,parent_elevation_ids=roots if method=='GROUP_BASED' else [],related_pages=sorted(rel),related_view_ids=sorted(allowed_views or []),schedule_source=r['source'],schedule_evidence='SHARED_CHILD_ROW_CONSENSUS' if shared_row_recovery else 'RELATED_SCHEDULE_ROW_CONSENSUS' if method=='GROUP_BASED' and any(k in fallback.get(root,{}) for root in roots) else 'PARENT_OR_COMMON',used=used,possible_usage=possible,uncertainty_reasons=uncertainty,manual_audit_required=method!='GROUP_BASED')
    for f in findings:
        if f['status']=='REVIEW_REQUIRED':
            f['review_reason_codes']=f.get('review_reason_codes') or f.get('uncertainty_reasons') or [f['reason']]
    physical=physical_findings(findings)
    return dict(physical_findings=physical,physical_summary=dict(Counter(f['status'] for f in physical)),method=method,routing=routing,audit=audit,primary_groups=data.get('primary_groups',[]),validation_grouping='SECONDARY_CALLOUT' if method=='GROUP_BASED' else 'COMMON_SCHEDULE',secondary_groups={k:sorted(v) for k,v in descendants.items()},schedule_applicability={str(n):sorted(rs) for n,rs in schedule_roots.items()},child_schedule_relationships={str(n):sorted(rs) for n,rs in child_links.items()},relationship_recovery=data.get('relationship_recovery',{}),parent_schedule_pages={r:[vp[r]] for r in descendants},related_schedule_consensus={r:[dict(category=k[0],code=k[1],pages=sorted(ps)) for k,ps in sorted(m.items())] for r,m in fallback.items()},v312_relationship_changes=data.get('v312_relationship_changes',[]),schedule_copy_pages={r:sorted(ps) for r,ps in governing.items()},unresolved_references=unresolved,findings=findings,summary=dict(Counter(f['status'] for f in findings)))


def validate(data,audit=None):
    """V3.13 rollout guard: new absence conclusions need verified evidence.
    The preserved V3.12 decision engine is used as a conservative reference,
    never to suppress a newly supported positive match or hide uncertainty.
    """
    from copy import deepcopy
    from phase3_validation_v312 import validate as baseline_validate
    previous=deepcopy(data)
    # Replays may contain recovered metadata from a prior V3.13 execution.
    for p in previous['pages']:
        # Keep V3_12 supplemental references in baseline.
        for r in p['references']:
            if 'v313_original_source_view' in r:r['source_view']=r['v313_original_source_view']
    old=baseline_validate(previous,audit); new=_validate_v313(data,audit)
    def key(f):
        b=f.get('bbox')
        return (f['page'],f['category'],f['code'],'view_id' in f,tuple(round(v,2) for v in b) if b else None,tuple(sorted(f.get('parent_elevation_ids',[]))))
    previous_fail={key(f) for f in old['findings'] if f['status']=='FAIL' and f.get('bbox')}
    old_by_key={key(f):f for f in old['findings']}
    audit=audit or {}
    verified=set(audit.get('verified_extraction_pages',[]))&set(audit.get('verified_scope_pages',[]))&set(audit.get('verified_relationship_pages',[]))
    guarded=[]
    for f in new['findings']:
        if f['status']!='FAIL' or key(f) in previous_fail:continue
        required={f['page'],*f.get('related_pages',[]),*f.get('applicable_pages',[])}
        if audit.get('drawing_set_complete') and audit.get('routing_confirmed') and required<=verified:continue
        guarded.append(dict(page=f['page'],code=f['code'],category=f['category'],kind=f['kind'],parent_elevation_ids=f.get('parent_elevation_ids',[]),reason=f['reason']))
        f['provisional_kind']=f['kind'];f['status']='REVIEW_REQUIRED';f['kind']='DRAWING_REVIEW' if 'view_id' in f else 'SCHEDULE_REVIEW'
        f['reason']='New absence conclusion after relationship or schedule evidence changes; verification required'
        f['review_reason_codes']=['NEW_ABSENCE_REQUIRES_VERIFICATION']
        f['baseline_review_reason_codes']=old_by_key.get(key(f),{}).get('review_reason_codes',[])
        f['baseline_status']=old_by_key.get(key(f),{}).get('status','NEW_CONTEXT')
        f.setdefault('uncertainty_reasons',[]).append(f['reason'])
    new['physical_findings']=physical_findings(new['findings']);new['physical_summary']=dict(Counter(f['status'] for f in new['physical_findings']));new['summary']=dict(Counter(f['status'] for f in new['findings']))
    new['baseline_comparison']={'version':'V3_12','physical_summary':old['physical_summary'],'summary':old['summary'],'new_absence_guard_count':len(guarded),'guarded_findings':guarded}
    new['engine_version']='V3_13'
    new['sheet_groups']=data.get('sheet_groups',{})
    new['v313_source_recovery']=data.get('v313_source_recovery',[])
    new['v313_sheet_parent_recovery']=data.get('v313_sheet_parent_recovery',[])
    new['v313_schedule_optional_pages']=[dict(page=p['page'],sheet=p['sheet_id'],ignored_warnings=p.get('v313_ignored_schedule_warnings',[])) for p in data['pages'] if p.get('v313_schedule_expectation')]
    new['v313_excluded_references']=[dict(page=p['page'],sheet=p['sheet_id'],**r) for p in data['pages'] for r in p['references'] if r.get('v313_excluded')]
    new['supplemental_references']=data.get('v312_supplemental_references',[])
    new['explicit_placeholder_evidence']=data.get('explicit_placeholder_evidence',{})
    return new
