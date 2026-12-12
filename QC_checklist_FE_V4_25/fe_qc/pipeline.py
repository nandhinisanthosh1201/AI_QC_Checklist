"""End-to-end FE QC flow (images / scans, free offline models only).

1. Detect required drawing views        OCR titles -> view regions
2. Detect cabinets and surroundings      black linework -> closed cells -> CABINET / OPEN / EQUIPMENT /
                                         WALL / PANEL / TRIM / OUTSIDE (+ continuation lines)
3. Identify side exposure                walk each cabinet edge row by row, see what is across it
4. Determine expected FE                 rules FE-01 ... FE-09
5. Detect actual FE indication           OCR 'FE' tags attached to the nearest matching side
6. Compare expected vs actual
7. Generate QC output JSON (+ annotated image)
"""
import os
from datetime import datetime

from .io_utils import load_pages
from .ocr import run_ocr
from .views import detect_views, check_required_views
from . import config as C
from . import geometry as G
from . import classify as K
from . import sides as S
from . import cabinets as CB
from .fe_detect import assign_fe_tags, compare, find_missed_fe, is_fe_text
from .report import annotate, markup

_RANK = {"N/A": 0, "INFO": 1, "PASS": 2, "WARNING": 3, "REVIEW": 4, "FAIL": 5}


def _worst(statuses):
    return max(statuses, key=lambda s: _RANK[s]) if statuses else "REVIEW"


def _in(v, ppi):
    return round(v / ppi, 1)


def analyse_elevation(img, view, texts, vector_segments=None, strict=False):
    region = view["region"]
    raw_vector_segments = vector_segments or []
    struct, ink = G.masks(img)
    h, v = G.line_masks(struct, texts, region, ink)
    vector_used = False
    if vector_segments:
        from .vector import masks as vmasks
        vh, vv = vmasks(vector_segments, img.shape, region)
        if vh.any() and vv.any():
            h, v = vh, vv
            vector_used = True
    # floor lines are often drawn grey ("by others" building line): allow grey ink when finding it
    h_ink = G.segments_mask(ink, region, horizontal=True)
    floor = G.find_floor(h | h_ink, v, region, texts)
    if not floor and vector_used:
        h, v = G.line_masks(struct, texts, region, ink)
        floor = G.find_floor(h | h_ink, v, region, texts)
        vector_used = False
    if not floor:
        return None, ["Floor line not found - cannot analyse this elevation."]
    bubbles = G.callout_mask(img) + G.text_bubbles(texts, floor["y"], G.elevation_top(h, floor, texts, v))
    ppi, scale_src = G.estimate_scale(texts, ink, floor, region, bubbles)
    # pixel settings were tuned at ~3.4 px/inch: redo the line extraction for sharper scans
    if 'fallback' in scale_src and view.get('nominal_scale_ratio'):
        ppi = 200 / view['nominal_scale_ratio']
        scale_src = 'fallback_nominal_title_scale (not independently verified)'
    elif view.get('nominal_scale_ratio'):
        # V4.0 scale sanity: a measured scale far from the printed title scale is a misread
        nominal = 200 / view['nominal_scale_ratio']
        import re as _re
        m = _re.search(r'\((\d+)/(\d+) dims agree\)', scale_src)
        weak = not m or int(m.group(1)) < 3
        if weak and vector_used and m:
            from .scale_v419 import vertical_support
            support = vertical_support(texts, vector_segments, ppi)
            if support >= 2:
                weak = False
                scale_src += f"; {support} independent vertical dimensions corroborate"
        if weak and abs(ppi - nominal) / nominal > C.V40_SCALE_TOLERANCE:
            scale_src = f'nominal_title_scale (measured {ppi:.2f} px/in rejected)'
            ppi = nominal
    k = max(1.0, ppi / C.FALLBACK_PX_PER_IN)
    if k > 1.2:
        h, v = vmasks(vector_segments, img.shape, region, ppi) if vector_used else G.line_masks(struct, texts, region, ink, k)
        f2 = G.find_floor(h | h_ink, v, region, texts)
        if f2 and abs(f2["y"] - floor["y"]) <= 4 * k:     # refine the floor, never jump to another line
            floor = f2
    dimension_axes_removed = 0
    if strict and vector_used:
        from .general_v47 import filter_dimensions
        clean_segments, dimension_axes_removed = filter_dimensions(vector_segments, texts, ppi)
        if dimension_axes_removed:
            h, v = vmasks(clean_segments, img.shape, region, ppi)
        vector_segments = clean_segments
    wall_breaks = []
    pale_removed = 0
    if strict and vector_used:
        from .wall_break_v424 import filter_scope
        vector_segments, wall_breaks, pale_removed = filter_scope(vector_segments, ppi)
        if wall_breaks:
            h, v = vmasks(vector_segments, img.shape, region, ppi)
            raw_vector_segments = vector_segments
    v, cut_lines = G.remove_section_lines(h, v, floor, bubbles, k, texts)
    h = G.remove_horizontal_section_lines(h, floor, bubbles, k)
    h, v, _ = G.remove_bubble_lines(h, v, bubbles, k)
    h, v = G.remove_tag_leaders(h, v, texts, k, ink, floor["y"])
    lab, cells, _ = G.build_cells(h, v, floor, region)
    parent = K.merge_bubbles(lab, cells, texts, ppi)
    K.assign_texts(lab, cells, texts, parent, bubbles)
    K.diagonal_marks(ink, h, v, texts, lab, cells, bubbles)
    K.classify(cells, ppi, parent, floor["y"], G.elevation_top(h, floor, texts, v), bubbles)
    uncertain = []
    if strict:
        from .validation_v21 import fragmented_swing
        from .validation_v23 import validate
        if vector_used:
            from .vector import swing_evidence
            swing_evidence(vector_segments, cells, lab)
            fragmented_swing(vector_segments, cells, lab)
        uncertain = validate(cells, vector_used, ppi)
    else:
        K.propagate_cabinet(lab, cells, ppi, floor["y"])
        K.mark_housed_equipment(lab, cells, ppi)
        K.propagate_cabinet(lab, cells, ppi, floor["y"])
    equipment_ids = []
    if strict and vector_used:
        from .end_v25 import equipment_leaders
        equipment_ids = equipment_leaders(cells, texts, vector_segments, ppi, floor["y"])
        from .end_v28 import labelled_ice
        ice_ids = labelled_ice(cells, ppi, floor["y"])
        uncertain = [i for i in uncertain if i not in equipment_ids + ice_ids]
    if strict and vector_used:
        from .validation_v26 import recover_drawers
        recovered_drawers = recover_drawers(cells, vector_segments, ppi, floor["y"])
        from .validation_v30 import recover
        recovered = recover(cells, vector_segments, ppi, floor['y'])
        from .recovery_v43 import recover as recover_v43
        extra = recover_v43(cells, vector_segments, ppi, floor["y"])
        uncertain = [i for i in uncertain if i not in recovered_drawers and i not in recovered and i not in extra]
    if strict:
        from .general_v47 import recover_simple, exclude_scope
        recovered_simple = recover_simple(cells, vector_segments or [], ppi)
        from .general_v49 import recover_stacked
        recovered_simple += recover_stacked(cells, vector_segments or [], ppi)
        from .recovery_v421 import recover_faces
        recovered_simple += recover_faces(cells, vector_segments or [], ppi)
        removed_scope = exclude_scope(cells)
        uncertain = [i for i in uncertain if i not in recovered_simple]
        uncertain += [i for i in removed_scope if i not in uncertain]
    if strict and vector_used:
        from .scope_v423 import reference_cells
        refs = reference_cells(cells, vector_segments, ppi)
        uncertain = [i for i in uncertain if i not in refs]
    stack_recovery = []
    door_screen = []
    if strict:
        from .door_v411 import screen
        # Untitled raster sheets can contain several elevations; the global
        # floor may belong to a different drawing. Only use local baselines
        # as an ambiguity safeguard in this unreliable context.
        baselines = G.segments(h_ink, True, max(30, int(12*ppi))) if not vector_used and view.get('type') == 'UNKNOWN' else []
        from .hardware_v413 import screen as hardware_screen
        door_screen = hardware_screen(cells, texts, raw_vector_segments, ppi, view.get("_hardware_rows", [])) if vector_used else []
        door_screen += screen(cells, ppi, floor["y"], baselines, img)
        excluded = {d["cell_id"] for d in door_screen if d["decision"] in ("EXCLUDED_DOOR", "EXCLUDED_GATE")}
        uncertain = [i for i in uncertain if i not in excluded]
        uncertain += [d["cell_id"] for d in door_screen if d["decision"] == "DOOR_OR_CABINET_REVIEW" and d["cell_id"] not in uncertain]
    K.open_knee_space(lab, cells, ppi)
    walls = G.wall_to_wall(texts, ink, floor["y"], ppi)
    if not strict: G.mark_beyond_walls(cells, walls, ppi)

    cont = S.continuation_xs(texts)
    strips = G.panel_strips(v, floor, ppi, struct)
    per_cell = S.side_rows(lab, cells, ppi, cont, strips, S.equipment_texts(texts), strict=strict)
    # find the individual cabinets first, then check only each cabinet's left and right end
    bounds = CB.dimension_boundaries(texts, ink, floor, region, bubbles)
    bounds_up = CB.dimension_boundaries(texts, ink, floor, region, bubbles,
                                        top_y=G.elevation_top(h, floor, texts, v))
    # all dark ink, coloured too: a black line partly overprinted by a blue blocking line is still
    # one line when judging whether stacked boxes are one cabinet
    import cv2
    dark = ((cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) < C.STRUCT_DARK_MAX) * 255).astype("uint8")
    units = CB.find_cabinets(cells, per_cell, floor["y"], ppi, bounds, snap=int(5 * k), black=dark,
                             bounds_upper=bounds_up)
    runs = CB.cabinet_sides(units, per_cell, snap=int(5 * k), ppi=ppi)
    # millwork that is not a cabinet box but still has visible faces: free-standing finished panels,
    # and end panels seen from inside an open space under the cabinet
    o_units, o_runs = CB.open_below_sides(units, lab, cells, ppi, cont, strips)
    p_units, p_runs = CB.free_panels(strips, lab, cells, ppi, floor["y"], cont, struct, ink, o_runs)
    if strict:
        # Panel-only FE applicability is not established by thin geometry alone.
        uncertain_panels = len(p_units) + len(o_units)
    else:
        units += p_units + o_units
        runs += p_runs + o_runs
        uncertain_panels = 0
    CB.deeper_unit_sides(runs, units, cells, strips, floor["y"], ppi)
    if strict:
        from .validation_v23 import reconcile_internal_sampling
        reconcile_internal_sampling(runs, units, ppi)
        from .end_v24 import wall_candidates, consolidate
        wall_candidates(runs, cells, strips, ppi, floor["y"])
        from .end_v25 import floating_walls, enclosure_faces
        floating_walls(runs, cells, ppi, floor["y"])
        from .validation_v26 import bounded_clearance
        if vector_used: bounded_clearance(runs, cells, vector_segments, texts, lab, ppi, floor["y"])
        runs = consolidate(runs, units, cells, strips, ppi)
        enclosure_faces(cells, units, runs, equipment_ids, ppi, floor["y"], texts)
        if vector_used:
            from .end_v27 import microwave_housing, continuation
            microwave_housing(cells, units, runs, ppi, floor["y"], texts, lab)
            continuation(runs, texts, vector_segments, ppi)
            from .end_v28 import depth_conflicts
            # V2.9: continuation-adjacent open regions cannot create physical panels.
            depth_conflicts(runs)
            from .validation_v30 import clearance
            clearance(runs, cells, lab, vector_segments, ppi, texts)
    for run in runs:
        from .end_v22 import evaluate
        run["eval"] = (evaluate if strict else S.evaluate_run)(run, cells, ppi, floor["y"])
        if run.get("depth_conflict"):
            run["eval"].update(expected_fe="VERIFY", neighbor="DEPTH", exposure="VERIFY")
            run["eval"]["notes"].append("V2.8 conflicting depth and equipment evidence; verify separate exposed surface.")
        if run.get("continuation_boundary"):
            run["eval"].update(expected_fe="VERIFY", neighbor="CONTINUATION", exposure="VERIFY")
            run["eval"]["notes"].append("V2.7 continuation boundary; check referenced view.")
        if run.get("bounded_clearance_in"):
            run["eval"]["notes"].append(f"V2.6 bounded clear corridor: {run['bounded_clearance_in']} inches to elevation boundary; no intervening component detected.")
        if run.get("wall_candidate"):
            run["eval"].update(expected_fe="VERIFY", neighbor="WALL_CANDIDATE", exposure="VERIFY")
            run["eval"]["notes"].append("Wall-like full-height region with adjacent cabinet edge; verify side-wall depth in plan.")
        if run.get("consolidated"):
            run["eval"]["notes"].append("V2.4 grouped same-profile continuous strip; confirm physical end-panel continuity.")
        if run.get("sampling_gap_repaired"):
            run["eval"]["notes"].append("V2.3 reciprocal cabinet adjacency: repaired tiny sampling gap; depth remains unverified.")
    v40_log = []
    if strict and vector_used:
        # V4.0: generalized re-decision of unresolved ends from native vectors + notes
        from .resolve_v40 import resolve
        v40_log = resolve(runs, vector_segments, texts, ppi, floor["y"])
        # V4.1: join door-sized pieces into real cabinets (dimension ticks decide boundaries)
        from .resolve_v40 import merge_units
        uncertain = merge_units(units, runs, bounds, bounds_up, cells, uncertain, ppi)
        from .resolve_v40 import end_panels
        pu, pr = end_panels(units, runs, vector_segments, texts, ppi, floor["y"])
        units += pu
        runs += pr
    if C.CHECK_UPPER_BOTTOMS:
        runs += CB.cabinet_bottoms(units, lab, cells, ppi, snap=int(5 * k))   # visible upper bottoms
    if strict:
        from .end_v21 import assess, assign
        for run in runs:
            if not run.get('v40_resolved'): assess(run, cells, ppi, region)
        from .continuity_v44 import reconcile, share_continuous
        if vector_used: reconcile(runs, units, ppi)
        from .casework_v45 import integrate
        if vector_used:
            integrate(units, runs, texts, vector_segments, ppi)
            from .general_v49 import recover_vanities
            recovered_vanities = recover_vanities(units, runs, cells, texts, vector_segments, ppi, floor["y"])
            uncertain = [i for i in uncertain if i not in recovered_vanities]
            from .adjacency_v46 import reconcile_walls
            reconcile_walls(runs, vector_segments, texts, ppi, floor["y"])
        from .general_v47 import reconcile_mixed
        reconcile_mixed(runs, units, ppi)
        from .general_v49 import preserve_partial
        preserve_partial(runs, units, ppi)
        stack_recovery = []
        if vector_used:
            from .stack_v414 import recover as recover_stack
            stack_recovery = recover_stack(units, runs, cells, raw_vector_segments, ppi, floor["y"])
            uncertain = [i for i in uncertain if not any(i in q["recovered_cells"] for q in stack_recovery)]
            if stack_recovery:
                # Reconcile only newly recovered neighbors; retain independent
                # partial-exposure decisions on preexisting cabinet sides.
                changed = {q["cabinet_id"] for q in stack_recovery}
                reconcile_mixed([r for r in runs if r["cabinet_id"] in changed or next((u.get("kind") for u in units if u["cabinet_id"] == r["cabinet_id"]), None) == "SINK_CASEWORK"], units, ppi)
        if vector_used:
            from .base_v415 import recover as recover_base
            stack_recovery += recover_base(units, runs, cells, raw_vector_segments, ppi, floor["y"], region)
            uncertain = [i for i in uncertain if not any(i in q["recovered_cells"] for q in stack_recovery)]
        if vector_used:
            from .panel_v417 import reconcile_wall_panels
            v40_log += reconcile_wall_panels(units, runs, cells, ppi)
            from .wall_v418 import reconcile as reconcile_wall_chain
            v40_log += reconcile_wall_chain(runs, cells, ppi)
        if vector_used:
            from .stack_v420 import recover as recover_identified_stack
            stack_recovery += recover_identified_stack(units, runs, cells, ppi, floor["y"])
            uncertain = [i for i in uncertain if not any(i in q["recovered_cells"] for q in stack_recovery)]
        if vector_used:
            from .row_v422 import recover as recover_row, reconcile_panels
            stack_recovery += recover_row(units, runs, cells, raw_vector_segments, ppi, floor["y"], bounds)
            uncertain = [i for i in uncertain if not any(i in q["recovered_cells"] for q in stack_recovery)]
            v40_log += reconcile_panels(units, runs, ppi)
        if vector_used:
            from .scope_v423 import recover_mixed
            stack_recovery += recover_mixed(units, runs, cells, raw_vector_segments, texts, ppi, floor['y'])
            uncertain = [i for i in uncertain if not any(i in q['recovered_cells'] for q in stack_recovery)]
        if vector_used:
            from .wall_break_v424 import recover_benches
            stack_recovery += recover_benches(units, runs, cells, vector_segments, ppi, floor["y"], wall_breaks, pale_removed)
            uncertain = [i for i in uncertain if not any(i in q["recovered_cells"] for q in stack_recovery)]
        unassigned = assign(texts, runs, ppi)
        if vector_used:
            share_continuous(runs, units, vector_segments, ppi)
    else:
        unassigned = assign_fe_tags(texts, runs, ppi)

    fy = floor["y"]
    left_x = min((c["x0"] for c in cells.values() if c["kind"] != "OUTSIDE"), default=region[0])
    side_checks, issues = [], []
    if uncertain: issues.append(f"Unconfirmed cabinet candidates: {uncertain}; manual review required.")
    if uncertain_panels: issues.append(f"{uncertain_panels} panel/open-below candidates require manual FE applicability review.")
    if strict and "fallback" in scale_src.lower(): issues.append("Unverified scale; manual review required.")
    order = {u["cabinet_id"]: k for k, u in enumerate(units)}
    face_order = {"left": 0, "right": 1, "bottom": 2}
    for i, run in enumerate(sorted(runs, key=lambda r: (order[r["cabinet_id"]], face_order[r["side"]]))):
        e = run["eval"]
        status, msg = compare(e["expected_fe"], bool(run["fe_tags"]))
        if strict and (run.get("ambiguous_fe") or (not run["fe_tags"] and (e["expected_fe"] == "VERIFY" or "fallback" in scale_src.lower()))):
            status, msg = "REVIEW", "Unresolved local end, tag association or scale evidence."
        run["status"] = status
        run["side_id"] = f"S{i + 1:02d}"
        run["message"] = msg
        side_checks.append({
            "side_id": f"S{i + 1:02d}",
            "cabinet_id": run["cabinet_id"],
            "cabinet_ids": run.get("cabinet_ids", [run["cabinet_id"]]),
            "cabinet_face": run["side"],
            "label": run.get("label"),
            "tier": run["zone"],
            "edge_x_px": run["edge_x"],
            "edge_from_left_in": _in(run["edge_x"] - left_x, ppi),
            "height_range_aff_in": [_in(fy - run["y1"], ppi), _in(fy - run["y0"], ppi)],
            "neighbor": e["neighbor"], "exposure": e["exposure"],
            "exposure_by_neighbor_in": e["exposure_by_neighbor_in"],
            "adjacency_intervals": e.get("intervals", []), "edge_coverage": e.get("coverage"), "continuous_exposure_in": e.get("continuous_exposure_in"),
            "rule_ids": e["rule_ids"], "expected_fe": e["expected_fe"],
            "actual_fe": bool(run["fe_tags"]),
            "fe_evidence": [t.as_dict() for t in run["fe_tags"]],
            "status": status, "message": msg, "notes": e["notes"],
            "cells": run["cells"], "wall_candidate": run.get("wall_candidate"), "consolidated": bool(run.get("consolidated"))})
    for t in unassigned:
        issues.append(f"FE tag at {t.as_dict()['bbox']} could not be matched to a cabinet side - review.")

    cabinets = []
    for u in units:
        sd = {}
        for r in runs:
            if r["side"] == "bottom" or u["cabinet_id"] not in r.get("cabinet_ids", [r["cabinet_id"]]): continue
            old = sd.get(r["side"])
            if old is None or _RANK[r["status"]] > _RANK[old["status"]]: sd[r["side"]] = r
        bot = next((r for r in runs if r["side"] == "bottom" and u["cabinet_id"] in r["cabinet_ids"]), None)
        if bot:
            sd["bottom"] = bot
        summ = {k: ({"neighbor": sd[k]["eval"]["neighbor"], "expected_fe": sd[k]["eval"]["expected_fe"],
                     "actual_fe": bool(sd[k]["fe_tags"]), "status": sd[k]["status"]} if k in sd else None)
                for k in ("left", "right", "bottom")}
        req = [summ[k] and summ[k]["expected_fe"] == "REQUIRED" for k in ("left", "right")]
        rule = "FE-03" if all(req) else ("FE-04" if all(summ[k] and summ[k]["expected_fe"] == "NOT_REQUIRED"
                                                       for k in ("left", "right")) else None)
        cabinets.append({"cabinet_id": u["cabinet_id"], "kind": u.get("kind", "CABINET"), "zone": u["zone"],
                         "bbox_px": [u["x0"], u["y0"], u["x1"], u["y1"]],
                         "width_in": _in(u["x1"] - u["x0"], ppi), "height_in": _in(u["y1"] - u["y0"], ppi),
                         "from_left_in": _in(u["x0"] - left_x, ppi), "cabinet_rule": rule,
                         "stack_compartments_px": u.get("stack_compartments", []),
                         "left": summ["left"], "right": summ["right"], "bottom": summ["bottom"],
                         "status": _worst([summ[k]["status"] for k in ("left", "right", "bottom")
                                           if summ[k]])})
    detail = {"wall_breaks": wall_breaks, "pale_reference_segments_removed": pale_removed, "stack_recovery": stack_recovery, "door_screen": door_screen, "dimension_axes_removed": dimension_axes_removed, "equipment_leader_cells": equipment_ids, "geometry_source": "pdf_vector" if vector_used else "raster", "unconfirmed_candidates": uncertain, "floor_y_px": fy, "walls_from_vif_dimension_x": walls, "scale_px_per_in": round(ppi, 3), "scale_source": scale_src,
              "section_lines_ignored_x": cut_lines,
              "continuation_lines": [t.text for t in cont],
              "cabinet_joints_from_dimensions_x": bounds,
              "upper_cabinet_joints_from_dimensions_x": bounds_up,
              "panel_strips_px": strips,
              "v40_sides": v40_log,
              "cells": [{"id": c["id"], "kind": c["kind"], "reason": c["reason"],
                         "bbox_px": [c["x0"], c["y0"], c["x1"], c["y1"]],
                         "w_in": c["w_in"], "h_in": c["h_in"], "text": c["text"][:60]}
                        for c in cells.values() if c["kind"] not in ("OUTSIDE", "BUBBLE")
                        and (c["kind"] != "TRIM")]}
    viz = {"cells": cells, "runs": runs, "units": units, "floor": floor, "lab": lab, "unassigned": unassigned,
           "ppi": ppi, "issues": issues}
    return {"detail": detail, "side_checks": side_checks, "cabinets": cabinets,
            "unassigned_fe": [t.as_dict() for t in unassigned], "_viz": viz}, issues


def run(path, out_dir="output", legacy=False, no_ocr=False, dpi=200):
    os.makedirs(out_dir, exist_ok=True)
    base = os.path.splitext(os.path.basename(path))[0]
    report = {"drawing": os.path.basename(path),
              "checked_at": datetime.now().isoformat(timespec="seconds"),
              "check": "Finished End (FE) QC",
              "engine": "FE V4.25 reference swing length guard", "pages": []}
    all_status = []
    from .input_v2 import pages
    for pno, (img, texts, segments, source) in enumerate(pages(path, legacy, dpi=dpi, no_ocr=no_ocr), start=1):
        if not segments and not no_ocr: texts += find_missed_fe(img, texts)      # tiny FE tags OCR skipped (same font as the ones read)
        from .views_v30 import isolate
        isolated = isolate(img, texts) if not legacy and segments else []
        views = isolated or detect_views(img, texts)
        for v in views:
            if v.get('region') is None:
                from .recovery_v43 import fallback_region
                fallback = fallback_region(img, v, views) if v['type'] == 'ELEVATION' else None
                v['region'] = fallback or [0,0,0,0]
                if fallback: v['isolation_fallback'] = True
        page = {"page": pno, "views": views, "view_check": check_required_views(views), "issues": [],
                "elevations": [], "text_source": source, "detected_fe": [t.as_dict() for t in texts if is_fe_text(t.text)]}
        # a cropped sheet with no view title at all: checked as an elevation; the missing-view
        # warning stands only if no cabinets are found in it
        untitled = all(v["type"] == "UNKNOWN" for v in views)
        non_elevation = bool(views) and all(v["type"] in ("PLAN", "SECTION", "DETAIL", "KEY PLAN") for v in views)
        if non_elevation:
            all_status.append("N/A")
            page["view_check"].update(status="N/A", note="No elevation on this sheet; FE elevation checks not applicable.")
        if page["view_check"]["status"] == "FAIL" and not untitled:
            page["issues"].append("Required view missing: " + ", ".join(page["view_check"]["missing_required"]))
            all_status.append("REVIEW")
        from .hardware_v413 import schedule_refs
        hardware_rows = schedule_refs(texts) if segments and not legacy else []
        vizs = []
        for view in views:
            if view["type"] not in ("ELEVATION", "UNKNOWN"):
                continue
            r = view["region"]
            vt = [t for t in texts if r[0] - 5 <= t.cx <= r[2] + 5 and r[1] - 5 <= t.cy <= r[3] + 40]
            if r[2] <= r[0] or r[3] <= r[1]:
                page['issues'].append(f"{view['view_id']}: view isolation failed.")
                all_status.append('REVIEW')
                continue
            if not legacy:
                from .fullpage_v30 import analyze
                res, issues = analyze(img, dict(view, _hardware_rows=hardware_rows), vt, segments, analyse_elevation)
            else:
                res, issues = analyse_elevation(img, view, vt, segments, strict=False)
            if view.get("isolation_fallback"):
                issues.append("Fallback view crop; verify isolation boundaries.")
            if issues and not legacy: all_status.append("REVIEW")
            page["issues"] += [f"{view['view_id']}: {i}" for i in issues]
            if res is None:
                all_status.append("REVIEW")
                continue
            viz = res.pop("_viz")
            viz.setdefault("region", tuple(r))
            if not legacy:
                from .toe_kick import check
                tk, tk_issues = check(res, segments, r, vt)
                res['toe_kick_checks'] = tk
                res['toe_kick_issues'] = tk_issues
                viz['toe_kick_checks'] = tk
                all_status += [c['status'] for c in tk]
                if tk_issues:
                    page['issues'] += [f"{view['view_id']}: {i}" for i in tk_issues]
                    all_status.append('REVIEW')
            vizs.append(viz)
            all_status += [s["status"] for s in res["side_checks"]]
            if res["unassigned_fe"]:
                all_status.append("REVIEW")
            if not res["side_checks"]:
                page["issues"].append(f"{view['view_id']}: no cabinets detected.")
                all_status.append("REVIEW")
            page["elevations"].append({"view_id": view["view_id"], "title": view["title"], **res})
        if untitled and page["view_check"]["status"] == "FAIL":
            if any(e["side_checks"] for e in page["elevations"]):
                page["view_check"]["status"] = "PASS"
                page["view_check"]["note"] = "No view title on the sheet: checked as an elevation."
            else:
                page["issues"].append("Required view missing: " + ", ".join(page["view_check"]["missing_required"]))
                all_status.append("REVIEW")
        img_out = os.path.join(out_dir, f"{base}_p{pno}_qc.png")
        annotate(img, page, vizs, img_out)
        page["annotated_image"] = img_out
        mk_out = os.path.join(out_dir, f"{base}_p{pno}_markup.png")
        markup(img, vizs, mk_out, title=os.path.basename(path), review=bool(page.get("issues")) or (not vizs and not non_elevation))
        page["markup_image"] = mk_out
        # Render new marks independently of the drawing, so flattened legacy
        # annotations cannot be mistaken for this run's QC decisions.
        import numpy as np
        new_out = os.path.join(out_dir, f"{base}_p{pno}_new_marks.png")
        markup(np.full_like(img, 255), vizs, new_out,
               title="NEW MARKS ONLY - " + os.path.basename(path),
               review=bool(page.get("issues")) or (not vizs and not non_elevation))
        page["new_markup_image"] = new_out
        page["markup_note"] = "Composite retains all input pixels, including prior flattened annotations. New-marks-only output excludes the input drawing."
        page["ocr_text"] = [t.as_dict() for t in texts]
        report["pages"].append(page)

    report["overall_status"] = _worst(all_status)
    if report["overall_status"] == "INFO":
        report["overall_status"] = "PASS"
    sc = [s for p in report["pages"] for e in p["elevations"] for s in e["side_checks"]]
    report["summary"] = {"sides_checked": len(sc), **{k: sum(s["status"] == k for s in sc) for k in _RANK},
                         "cabinets": sum(len(e["cabinets"]) for p in report["pages"] for e in p["elevations"])}
    tk = [c for p in report['pages'] for e in p['elevations'] for c in e.get('toe_kick_checks', [])]
    report['toe_kick_summary'] = {k: sum(c['status']==k for c in tk) for k in ('PASS','FAIL','REVIEW')}
    import json
    with open(os.path.join(out_dir, base + "_fe_qc.json"), "w") as f: json.dump(report, f, indent=2)
    # Export annotated raster sheets, retaining original page width.
    if os.path.splitext(path)[1].lower()=='.pdf':
        from .pdf_output import export
        report['annotated_pdf'] = export(path, report, out_dir, base)
        report['new_markup_pdf'] = export(path, report, out_dir, base, image_key='new_markup_image', suffix='_new_marks_only.pdf')
    return report
