"""V4.0 generalized end-exposure resolver.

Re-decides every cabinet end that the geometry pass left as OPEN / UNKNOWN / WALL_CANDIDATE /
EQUIPMENT using drawing-independent evidence read from the native PDF vectors and text:

  HIDDEN   - the cabinet box continues past the edge (top and bottom box lines run on and another
             vertical edge closes the next box): the edge is a door/joint line inside a run.
  HIDDEN   - a solid wall line stands within a filler gap (<= V40_WALL_GAP_IN) and runs past the
             cabinet's height, with no glazing/window note and no break symbol on it.
  EXPOSED  - anything else that is open: clear space (CLR / VERIFY), knee space, equipment or
             furniture "by others", glazing, a wall that breaks off, or no closing line at all.
  VERIFY   - continuation to another sheet (kept from the earlier pass).

No project-specific coordinates or sizes; all distances are in real inches via the sheet scale.
"""
import math
import re

from . import config as C

RESOLVE_FROM = {"OPEN", "UNKNOWN", "WALL_CANDIDATE", "WALL", "DEPTH"}
EXPOSE_WORDS = re.compile(r"\b(BY OTHERS|CLR|CLEAR|VERIFY|OPEN|GLAZING|WINDOW|REFRIGERATOR|REF-?\d|"
                          r"CUBBIES|WORKSTATION|DISHWASHER|MICROWAVE|ICE|KNEE|SUPPORT)\b", re.I)
GLAZING_WORDS = re.compile(r"\b(GLAZING|WINDOW|WINDOWN|STOREFRONT|SIDELITE|DOOR BY OTHERS)\b", re.I)


def _solid(seg):
    a, b, dashed, grey, _w = seg
    return not dashed and grey <= C.V40_DARK_MAX


def _split(segments, ppi):
    """Solid horizontal / vertical / short-diagonal segments, plus long door-swing diagonals."""
    hs, vs, ds, swings = [], [], [], []
    for s in segments or []:
        (x0, y0), (x1, y1) = s[0], s[1]
        dx, dy = abs(x1 - x0), abs(y1 - y0)
        if math.hypot(dx, dy) >= 4 * ppi and dx > 0.15 * dy and dy > 0.15 * dx:
            swings.append(((x0 + x1) / 2, (y0 + y1) / 2))      # door swing marks (solid or dashed)
        if not _solid(s):
            continue
        if dy <= 0.6 and dx >= 0.5 * ppi:
            hs.append((min(x0, x1), max(x0, x1), (y0 + y1) / 2))
        elif dx <= 0.6 and dy >= 0.5 * ppi:
            vs.append(((x0 + x1) / 2, min(y0, y1), max(y0, y1)))
        elif 0.2 * ppi <= math.hypot(dx, dy) <= 4 * ppi and dx > 0.2 * dy and dy > 0.2 * dx:
            ds.append(((x0 + x1) / 2, (y0 + y1) / 2))
    return hs, vs, ds, swings


def _merge_v(vs, tol):
    """Join collinear vertical pieces (a wall drawn as several strokes)."""
    out = []
    for x, a, b in sorted(vs, key=lambda v: (round(v[0] / tol), v[1])):
        if out and abs(out[-1][0] - x) <= tol and a <= out[-1][2] + tol:
            px, pa, pb = out[-1]
            out[-1] = (px, pa, max(pb, b))
        else:
            out.append((x, a, b))
    return out


def _covers(hs, y, xa, xb, tol):
    """True when solid horizontal line(s) at height y cover x-range [xa, xb]."""
    lo, hi = min(xa, xb), max(xa, xb)
    pieces = sorted((max(lo, x0), min(hi, x1)) for x0, x1, yy in hs if abs(yy - y) <= tol and x1 > lo and x0 < hi)
    cur = lo
    for a, b in pieces:
        if a > cur + tol:
            return False
        cur = max(cur, b)
    return cur >= hi - tol


def features(run, hs, vs, ds, swings, texts, ppi, floor_y):
    E, y0, y1 = run["edge_x"], run["y0"], run["y1"]
    d = -1 if run["side"] == "left" else 1
    h = max(1.0, y1 - y0)
    tol = C.V40_LINE_TOL_IN * ppi
    probe = C.V40_PROBE_IN * ppi
    f = {"edge_x": round(E), "side": run["side"], "zone": run["zone"], "height_in": round(h / ppi, 1)}

    # 1. box continuity: a box line in the top band and one in the bottom band both run on past the
    #    edge, and a further vertical edge closes the next box. Bands tolerate detected cabinet
    #    extents that sit slightly inside the drawn box; the floor line is never a box line.
    cont = C.V40_CONTINUE_IN * ppi
    band = 0.25 * h

    def band_lines(lo, hi):
        return sorted({round(yy) for x0, x1, yy in hs if lo <= yy <= hi and abs(yy - floor_y) > 1.0 * ppi})

    top_ys = band_lines(y0 - tol, y0 + band)
    bot_ys = band_lines(y1 - band, y1 + tol)
    top_on = [y for y in top_ys if _covers(hs, y, E, E + d * cont, 0.3 * ppi)]
    bot_on = [y for y in bot_ys if _covers(hs, y, E, E + d * cont, 0.3 * ppi)]
    closing = [x for x, a, b in vs if 0.5 * ppi < d * (x - E) <= probe and a <= y0 + band and b >= y1 - band]
    far = min((d * (x - E) for x in closing), default=None)
    box_closed = bool(far) and any(_covers(hs, y, E, E + d * far, 0.3 * ppi) for y in top_on) \
        and any(_covers(hs, y, E, E + d * far, 0.3 * ppi) for y in bot_on)
    # door swing diagonals inside the next box = the next box is a cabinet door, not open space
    span = far if far else min(probe, 30 * ppi)
    xa, xb = sorted((E + d * 0.5 * ppi, E + d * span))
    door_beyond = sum(1 for x, y in swings if xa <= x <= xb and y0 <= y <= y1) >= 2
    if (top_on or bot_on) and door_beyond and far:
        box_closed = True
    # an exposure note inside the next "box" (OPEN TO WALL, BY OTHERS, CLR...) means it is an
    # opening framed by countertop / panel lines, not another cabinet
    if far:
        na, nb = sorted((E, E + d * far))
        yb = y1 + (0 if run["zone"] == "UPPER" else 5 * ppi)
        f["notes_in_next"] = [t.text for t in texts if na <= t.cx <= nb and y0 <= t.cy <= yb and EXPOSE_WORDS.search(t.text)][:4]
    else:
        f["notes_in_next"] = []
    if f["notes_in_next"]:
        box_closed = False
    f["door_beyond"] = door_beyond
    f.update(top_continues=bool(top_on), bottom_continues=bool(bot_on), box_continues=bool(box_closed),
             next_edge_in=round(far / ppi, 2) if far else None)

    # 2. nearest wall-like line: vertical, within probe, spanning most of the cabinet height and
    #    running past it (a wall reaches well above a base / below an upper)
    walls = []
    for x, a, b in _merge_v(vs, 0.15 * ppi):
        gap = d * (x - E)
        stack_top = run.get("_stack_top", y0)
        if a > stack_top - 1.0 * ppi:
            continue    # stops at the cabinet top: the cabinet's own end / scribe line, not a room wall
        if -0.2 * ppi <= gap <= probe and min(b, y1) - max(a, y0) >= 0.8 * h:
            beyond = (y0 - a) + (b - y1)
            walls.append((gap, x, a, b, beyond))
    near = [w for w in walls if w[0] <= C.V40_WALL_GAP_IN * ppi and w[0] > 0.05 * ppi and w[4] >= 6 * ppi]
    wall = min(near, default=None)
    f["wall_gap_in"] = round(wall[0] / ppi, 2) if wall else None
    # how the wall-like line ends: a room wall runs down to the floor line
    f["wall_to_floor"] = bool(wall) and wall[3] >= floor_y - 2 * ppi
    f["wall_above_in"] = round((y0 - wall[2]) / ppi, 1) if wall else None
    # wall break symbol (zig-zag) drawn on that wall line next to the cabinet's height
    if wall:
        wx = wall[1]
        f["wall_break"] = sum(1 for x, y in ds if abs(x - wx) <= 1.2 * ppi and y0 + 1 * ppi <= y <= y1 - 1 * ppi) >= 3
    else:
        f["wall_break"] = False

    # 3. notes just beyond the end, at the cabinet's height band. With a wall in the filler gap,
    #    only notes between the cabinet and that wall count (notes past the wall describe the room
    #    next door, e.g. glazing beyond a wall).
    reach = (wall[0] + 0.5 * ppi) if wall else probe
    lo_x, hi_x = sorted((E, E + d * reach))
    near_txt = [t.text for t in texts if lo_x <= t.cx <= hi_x and y0 - 8 * ppi <= t.cy <= y1 + 8 * ppi]
    f["notes_beyond"] = [s for s in near_txt if EXPOSE_WORDS.search(s)][:6]
    f["glazing_beyond"] = any(GLAZING_WORDS.search(s) for s in near_txt)
    # a "CLR" dimension written over the gap between the end and the line beyond it = open space
    if wall:
        g0, g1 = sorted((E - d * 0.5 * ppi, wall[1] + d * 0.5 * ppi))
        f["clear_dim_over_gap"] = any(re.search(r"\bCLR\b", t.text, re.I) and g0 <= t.cx <= g1 + 3 * ppi
                                      and (t.x0 <= g1 and t.x1 >= g0) for t in texts)
    else:
        f["clear_dim_over_gap"] = False
    return f


def _exposed_by_note(f):
    return f["glazing_beyond"] or f["wall_break"] or f["clear_dim_over_gap"]


def decide(f, prior):
    """Return (neighbor, expected_fe, reason).

    Decision table (validated on 50 sheets / 2 projects, see README_V40.md):
      prior OPEN, base/tall           -> exposed (knee spaces, open ends, panels)
      prior OPEN, upper               -> hidden if the box/door continues or a wall line is within the filler gap
      prior UNKNOWN                   -> hidden if a door/box continues; hidden if a wall line is within the
                                         filler gap (except tall MID units); otherwise exposed
      prior WALL_CANDIDATE / WALL     -> hidden
      any hidden decision             -> exposed instead when glazing / window, a wall break or a CLR
                                         dimension is found between the end and that line
    """
    zone = f["zone"]
    wall = f["wall_gap_in"] is not None
    door = f["box_continues"] or (f.get("door_beyond") and not f.get("notes_in_next"))
    note = _exposed_by_note(f)
    if prior == "CONTINUATION":
        return "CONTINUATION", "VERIFY", "continuation to another view"
    if prior == "OPEN":
        if zone == "UPPER" and not note and (door or wall):
            return ("CABINET", "NOT_REQUIRED", "upper box continues past a door line") if door else \
                   ("WALL", "NOT_REQUIRED", f"upper hung against a wall {f['wall_gap_in']} in away")
        return "OPEN", "REQUIRED", "open space beside the end"
    if prior in ("WALL_CANDIDATE", "WALL"):
        if note:
            return "OPEN", "REQUIRED", "wall-like line is glazing / breaks off / clear space"
        return "WALL", "NOT_REQUIRED", "full-height wall beside the end"
    # UNKNOWN / DEPTH
    if door and not note:
        return "CABINET", "NOT_REQUIRED", "cabinet box / door continues past this line"
    if wall and zone != "MID" and not note:
        return "WALL", "NOT_REQUIRED", f"wall {f['wall_gap_in']} in beyond the end (filler gap)"
    why = ("glazing / window beside the end" if f["glazing_beyond"] else
           "clear-space dimension over the gap" if f["clear_dim_over_gap"] else
           "wall breaks off beside the end" if f["wall_break"] else
           "; ".join(f["notes_beyond"][:2]) or "no wall or cabinet closes this end")
    return "OPEN", "REQUIRED", why


def resolve(runs, segments, texts, ppi, floor_y):
    """Override run['eval'] for ends left unresolved by the geometry pass. Returns per-side evidence."""
    hs, vs, ds, swings = _split(segments, ppi)
    _mark_stacks(runs, ppi)
    log = []
    for run in runs:
        if run["side"] not in ("left", "right") or "eval" not in run:
            continue
        e = run["eval"]
        prior = e.get("neighbor")
        f = features(run, hs, vs, ds, swings, texts, ppi, floor_y)
        f["prior_neighbor"] = prior
        if prior in RESOLVE_FROM or prior == "CONTINUATION":
            nb, exp, why = decide(f, prior)
            # keep explicit appliance/equipment exposure unless the box clearly continues
            if prior in ("EQUIPMENT_REMOVABLE", "EQUIPMENT") and nb == "WALL":
                nb, exp, why = prior, e["expected_fe"], "equipment beside the end (earlier pass)"
            e.update(neighbor=nb, expected_fe=exp,
                     exposure={"REQUIRED": "EXPOSED", "NOT_REQUIRED": "CONCEALED"}.get(exp, "VERIFY"))
            e.setdefault("notes", []).append(f"V4.0: {why}")
            e.setdefault("rule_ids", []).append("FE-V40")
            run["v40_resolved"] = True
            run.pop("wall_candidate", None)
            run.pop("ambiguous_fe", None)
            f["v40_neighbor"], f["v40_expected"] = nb, exp
        log.append({"cabinet_id": run["cabinet_id"], **f})
    return log


# ---------------------------------------------------------------------------------------------
# V4.1: stacked tall cabinets, cabinet grouping for the report
# ---------------------------------------------------------------------------------------------

def _stack_pairs(runs, ppi):
    """Pairs of end runs on the same side of a unit sitting directly on another (tall cabinet
    drawn as an upper section on a lower section): same edge within 1 in, vertical gap <= 1.5 in."""
    ends = [r for r in runs if r["side"] in ("left", "right")]
    pairs = []
    for i, a in enumerate(ends):
        for b in ends[i + 1:]:
            if a["side"] != b["side"] or a["cabinet_id"] == b["cabinet_id"]:
                continue
            if abs(a["edge_x"] - b["edge_x"]) > 1.0 * ppi:
                continue
            top, low = (a, b) if a["y0"] < b["y0"] else (b, a)
            if -0.5 * ppi <= low["y0"] - top["y1"] <= 1.5 * ppi:
                pairs.append((top, low))
    return pairs


def _mark_stacks(runs, ppi):
    for top, low in _stack_pairs(runs, ppi):
        st = min(top.get("_stack_top", top["y0"]), low.get("_stack_top", low["y0"]), top["y0"])
        top["_stack_top"] = low["_stack_top"] = st
        top["_stack_partner"], low["_stack_partner"] = low["cabinet_id"], top["cabinet_id"]


def merge_stacks(runs, ppi):
    """One FE covers one physical tall side: a tag on either section satisfies both, and a missing
    FE is reported once (on the lower section)."""
    for top, low in _stack_pairs(runs, ppi):
        et, el = top.get("eval", {}), low.get("eval", {})
        tags = list(top.get("fe_tags") or []) + list(low.get("fe_tags") or [])
        if tags:
            top["fe_tags"] = low["fe_tags"] = tags
            top["ambiguous_fe"] = low["ambiguous_fe"] = False
            continue
        if et.get("expected_fe") == "REQUIRED" and el.get("expected_fe") == "REQUIRED":
            et.update(expected_fe="NOT_REQUIRED", neighbor="STACKED", exposure="CONCEALED")
            et.setdefault("notes", []).append(
                f"V4.1: same tall side as {low['cabinet_id']} - one FE for the whole side, reported there.")


def merge_units(units, runs, bounds, bounds_up, cells, uncertain, ppi):
    """Join door-sized pieces into the real cabinets. Pieces are joined across a line V4 judged a
    door/joint line, unless a dimension-string tick says a cabinet boundary is there; a gap with a
    tick in it is closed up to the tick. Returns the unconfirmed candidates still outside every unit."""
    def run_of(cid, side):
        return next((r for r in runs if r["side"] == side and r["cabinet_id"] == cid), None)

    def joint(r):
        return r is not None and r.get("eval", {}).get("neighbor") == "CABINET" \
            and r["eval"].get("expected_fe") != "REQUIRED" and not r.get("fe_tags")

    def rename(old, new):
        for r in runs:
            if r["cabinet_id"] == old:
                r["cabinet_id"] = new
            if old in r.get("cabinet_ids", []):
                r["cabinet_ids"] = [new if c == old else c for c in r["cabinet_ids"]]

    for zone in sorted({u["zone"] for u in units}):
        ticks = bounds_up if zone == "UPPER" else bounds if zone == "BASE" else list(bounds) + list(bounds_up)
        row = sorted([u for u in units if u["zone"] == zone and u.get("kind", "CABINET") == "CABINET"],
                     key=lambda u: u["x0"])
        i = 0
        while i < len(row) - 1:
            a, b = row[i], row[i + 1]
            ra, rb = run_of(a["cabinet_id"], "right"), run_of(b["cabinet_id"], "left")
            same_row = abs(a["y0"] - b["y0"]) <= 1.5 * ppi and abs(a["y1"] - b["y1"]) <= 1.5 * ppi
            gap = b["x0"] - a["x1"]
            if not (same_row and -0.5 * ppi <= gap <= 30 * ppi and joint(ra) and joint(rb)):
                i += 1
                continue
            inner = [t for t in ticks if a["x1"] - 1.0 * ppi < t < b["x0"] + 1.0 * ppi]
            if not inner:
                a["x1"] = b["x1"]
                runs[:] = [r for r in runs if r is not ra and r is not rb]
                rename(b["cabinet_id"], a["cabinet_id"])
                units.remove(b)
                row.pop(i + 1)
                a.setdefault("merged_from", []).append(b["cabinet_id"])
                continue
            if gap > 1.0 * ppi:
                t = min(inner, key=lambda t: abs(t - (a["x1"] + b["x0"]) / 2))
                a["x1"] = b["x0"] = t
                ra["edge_x"] = rb["edge_x"] = t
            i += 1
    inside = lambda c: any(u["x0"] - 2 <= (c["x0"] + c["x1"]) / 2 <= u["x1"] + 2 and
                           u["y0"] - 2 <= (c["y0"] + c["y1"]) / 2 <= u["y1"] + 2 for u in units)
    return [i for i in uncertain if not (i in cells and inside(cells[i]))]


def end_panels(units, runs, segments, texts, ppi, floor_y):
    """Full-height end panels (two parallel lines 0.4-1.6 in apart) at the ends of a run that span
    the backsplash gap between an upper and a base. Their faces in that gap are checked:
    inner face -> FE required (seen across the backsplash); outer face -> FE required unless a wall
    stands within the filler gap. Cabinet ends against such a panel need no FE of their own."""
    hs, vs, ds, swings = _split(segments, ppi)
    vs = _merge_v(vs, 0.1 * ppi)
    new_units, new_runs, n = [], [], 0
    ups = [u for u in units if u["zone"] == "UPPER"]
    bas = [u for u in units if u["zone"] == "BASE"]
    if not ups or not bas:
        return new_units, new_runs
    top_of_splash = max(u["y1"] for u in ups)
    bot_of_splash = min(u["y0"] for u in bas)
    if bot_of_splash - top_of_splash < 6 * ppi:
        return new_units, new_runs
    run_x0 = min(u["x0"] for u in ups + bas)
    run_x1 = max(u["x1"] for u in ups + bas)
    for end, xe in (("left", run_x0), ("right", run_x1)):
        cand = sorted({round(x) for x, a, b in vs if abs(x - xe) <= 2.5 * ppi
                       and a <= top_of_splash + 0.5 * ppi and b >= bot_of_splash - 0.5 * ppi})
        pair = None
        for i, x1 in enumerate(cand):
            for x2 in cand[i + 1:]:
                if 0.4 * ppi <= x2 - x1 <= 1.6 * ppi:
                    pair = (x1, x2)
                    break
            if pair:
                break
        if not pair:
            continue
        outer, inner = (pair[0], pair[1]) if end == "left" else (pair[1], pair[0])
        n += 1
        pid = f"PNL-{n:02d}"
        new_units.append({"cabinet_id": pid, "zone": "PANEL", "kind": "PANEL", "x0": min(pair), "x1": max(pair),
                          "y0": top_of_splash, "y1": bot_of_splash})
        # outer face: is a wall within the filler gap beyond it?
        d = -1 if end == "left" else 1
        wall = [x for x, a, b in vs if 0.3 * ppi < d * (x - outer) <= C.V40_WALL_GAP_IN * ppi
                and a <= top_of_splash - 6 * ppi and b >= bot_of_splash]
        # the outer line itself may be the room wall: it rises well above the wall cabinets
        cab_top = min(u["y0"] for u in ups)
        if any(abs(x - outer) <= 0.15 * ppi and a <= cab_top - 6 * ppi for x, a, b in vs):
            wall.append(outer)
        near_txt = [t.text for t in texts if min(outer, outer + d * 36 * ppi) <= t.cx <= max(outer, outer + d * 36 * ppi)
                    and top_of_splash - 12 * ppi <= t.cy <= floor_y and EXPOSE_WORDS.search(t.text)]
        outer_exposed = not wall or bool(near_txt)
        for side, x, exp, why in (
                (end, outer, "REQUIRED" if outer_exposed else "NOT_REQUIRED",
                 ("outer face beside " + (near_txt[0] if near_txt else "open space")) if outer_exposed else "outer face against wall"),
                ("right" if end == "left" else "left", inner, "REQUIRED", "inner face seen across the backsplash")):
            new_runs.append({
                "cabinet_id": pid, "cabinet_ids": [pid], "side": side, "edge_x": x, "y0": top_of_splash,
                "y1": bot_of_splash, "zone": "PANEL", "rows": [], "cells": [], "label": "END PANEL",
                "enclosure": True, "v40_resolved": True, "fe_tags": [],
                "eval": {"neighbor": "OPEN" if exp == "REQUIRED" else "WALL", "expected_fe": exp,
                         "exposure": "EXPOSED" if exp == "REQUIRED" else "CONCEALED",
                         "exposure_by_neighbor_in": {}, "rule_ids": ["FE-V41-PANEL"], "notes": [f"V4.1 end panel: {why}"]}})
        # cabinet ends that butt against the panel are covered by it
        for r in runs:
            if r["side"] == end and abs(r["edge_x"] - inner) <= 1.6 * ppi and "eval" in r:
                r["eval"].update(neighbor="END_PANEL", expected_fe="NOT_REQUIRED", exposure="CONCEALED")
                r["eval"].setdefault("notes", []).append(f"V4.1: end covered by end panel {pid}")
                r["v40_resolved"] = True
    return new_units, new_runs
