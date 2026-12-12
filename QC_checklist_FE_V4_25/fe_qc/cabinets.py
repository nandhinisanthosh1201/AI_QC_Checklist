"""Step 2c: find the individual cabinets.

Cabinet boxes (classified cells) are grouped by height zone (BASE / MID / UPPER) and by touching
side-to-side. A group is then cut into separate cabinets at the cabinet joints given by the
dimension chain under the elevation (e.g. 40 CLR | 28 | 18 | 36 | 18) - but only where the
drawing really has a cabinet line at that position. Door-meeting lines and shelf lines inside a
cabinet are therefore never treated as cabinet ends.
"""
import re
import numpy as np
from . import geometry as G
from .sides import zone_of

_NUM = re.compile(r"^-?\s*(\d+(?:\.\d+)?)")
SNAP_PX = 5


def dimension_boundaries(texts, ink, floor, region, bubbles=(), top_y=None):
    """x positions of the extension lines that bound each horizontal dimension under the floor -
    or, with top_y, of the dimension chain ABOVE the elevation (wall cabinets are dimensioned there,
    e.g. 4 x 20 5/8 EQ, while the chain under the floor gives the base run)."""
    x0, y0, x1, y1 = region
    below = np.zeros_like(ink)
    if top_y is None:
        below[floor["y"] + 2:y1, x0:x1] = ink[floor["y"] + 2:y1, x0:x1]
        side = lambda t: t.cy > floor["y"]
    else:
        below[y0:max(y0, top_y - 2), x0:x1] = ink[y0:max(y0, top_y - 2), x0:x1]
        side = lambda t: t.cy < top_y
    for t in texts:                      # digit strokes ("1" of 11/16) are not extension lines
        below[max(0, int(t.y0) - 1):int(t.y1) + 2, max(0, int(t.x0) - 1):int(t.x1) + 2] = 0
    _hs = sorted(t.y1 - t.y0 for t in texts if side(t) and _NUM.match(t.text.strip())
                 and (t.y1 - t.y0) <= 1.5 * (t.x1 - t.x0) + 2)
    # an extension line runs from the drawing down to its dimension line: at least ~ one text height.
    # Digit strokes of unread fractions and bubble-line stubs below the floor are shorter.
    _min = max(8, int(0.9 * _hs[len(_hs) // 2])) if _hs else 8
    ext = G.segments(below, False, _min)
    # a section line running down into its bubble below the floor is not an extension line
    ext = [e for e in ext if not any(G.leaves_bubble(e["x"], e["y1"], b, True) for b in bubbles)]
    xs = []
    nums = [t for t in texts if side(t) and _NUM.match(t.text.strip())
            and (t.y1 - t.y0) <= 1.5 * (t.x1 - t.x0) + 2]
    hmed = float(np.median([t.y1 - t.y0 for t in nums])) if nums else 0
    for t in texts:
        if not side(t) or not _NUM.match(t.text.strip()):
            continue
        if (t.y1 - t.y0) > 1.5 * (t.x1 - t.x0):        # vertical dimension label
            continue
        if (t.y1 - t.y0) < 0.7 * hmed:                  # small font: part of a fraction (35 11/16)
            continue
        if any(b[0] <= t.cx <= b[2] and b[1] <= t.cy <= b[3] for b in bubbles):
            continue                                    # section / detail bubble number, not a dimension
        span = [e for e in ext if e["y0"] - 6 <= t.cy <= e["y1"] + 6]
        left = [e["x"] for e in span if e["x"] < t.x0 - 1]
        right = [e["x"] for e in span if e["x"] > t.x1 + 1]
        if left and right:
            xs += [max(left), min(right)]
    xs.sort()
    merged = []
    for x in xs:
        if merged and x - merged[-1] <= SNAP_PX:
            continue
        merged.append(x)
    return merged


def _panel_split(A, B, cells, ppi):
    """The joint between stacked boxes A (above) and B (below) also cuts the finished end panel
    beside them: a narrow PANEL cell ending at A's bottom with another starting at B's top, right
    beside the boxes. Separate boxes each carry their own end panel; a shelf line stops inside."""
    near = 4 * ppi
    x0, x1 = min(A["x0"], B["x0"]), max(A["x1"], B["x1"])
    pan = [c for c in cells.values() if c["kind"] == "PANEL"
           and (0 <= x0 - c["x1"] <= near or 0 <= c["x0"] - x1 <= near)]
    return any(abs(p["y1"] - A["y1"]) <= 4 and abs(q["y0"] - B["y0"]) <= 4
               and min(p["x1"], q["x1"]) - max(p["x0"], q["x0"]) >= 0 for p in pan for q in pan)


def _one_box_groups(cab, black, ppi, cells=None):
    """Cabinet cells stacked in one column are parts of ONE cabinet box (e.g. a tall pantry whose
    door area is crossed by adjustable-shelf marks or a single rail line) unless a DOUBLE solid line
    separates them: the bottom of one box and the top of the next with a gap between, or a
    countertop band. That is how separate stacked cabinets (upper / microwave cabinet / base) are
    drawn."""
    par = {cid: cid for cid in cab}

    def find(a):
        while par[a] != a:
            par[a] = par[par[a]]
            a = par[a]
        return a
    if black is None:
        return find
    ids = sorted(cab, key=lambda i: cab[i]["y0"])
    for a in ids:
        A = cab[a]
        for b in ids:
            B = cab[b]
            if B["y0"] <= A["y1"] or B["y0"] - A["y1"] > ppi + 6:
                continue
            xa, xb = max(A["x0"], B["x0"]) + 1, min(A["x1"], B["x1"]) - 1
            if xb - xa < 0.8 * min(A["x1"] - A["x0"], B["x1"] - B["x0"]) - 2 or xb - xa < 4:
                continue
            band = black[A["y1"]:B["y0"] + 1, xa:xb + 1] > 0
            solid = band.mean(axis=1) >= 0.8 if band.size else np.zeros(0, bool)
            runs = int(np.sum(solid[1:] & ~solid[:-1]) + (1 if solid.size and solid[0] else 0))
            if runs <= 1 and cells and _panel_split(A, B, cells, ppi):
                continue                       # the joint runs through the end panel: two boxes
            if runs <= 1:                      # one line (or only dashes): same box
                par[find(a)] = find(b)
    return find


def find_cabinets(cells, per_cell, floor_y, ppi, bounds, snap=SNAP_PX, black=None, bounds_upper=None):
    from . import config as C
    cab = {cid: c for cid, c in cells.items() if c["kind"] == "CABINET"}
    zone = {cid: zone_of(c, floor_y, ppi) for cid, c in cab.items()}
    # one cabinet box split only by shelf marks: one zone for the whole box
    root = _one_box_groups(cab, black, ppi, cells)
    boxes = {}
    for cid in cab:
        boxes.setdefault(root(cid), []).append(cid)
    for members in boxes.values():
        if len(members) > 1:
            u = {"x0": min(cab[m]["x0"] for m in members), "y0": min(cab[m]["y0"] for m in members),
                 "x1": max(cab[m]["x1"] for m in members), "y1": max(cab[m]["y1"] for m in members)}
            z = zone_of(u, floor_y, ppi)
            for m in members:
                zone[m] = z
    # a short box (top drawer / rail band) stacked right on a full cabinet box of the same width
    # belongs to that cabinet's zone (its own centre can fall just past a zone line)
    short = {cid for cid, c in cab.items() if (c["y1"] - c["y0"]) / ppi < 8}
    for a in short:
        A = cab[a]
        cover = {}
        for b, B in cab.items():
            if b in short:
                continue
            ov = min(A["x1"], B["x1"]) - max(A["x0"], B["x0"])
            vgap = max(A["y0"], B["y0"]) - min(A["y1"], B["y1"])
            if ov > 0 and vgap <= ppi + 4:
                cover[zone[b]] = cover.get(zone[b], 0) + ov
        if cover:
            z, ov = max(cover.items(), key=lambda kv: kv[1])
            if ov >= 0.7 * (A["x1"] - A["x0"]):
                zone[a] = z
    par = {cid: cid for cid in cab}

    def find(a):
        while par[a] != a:
            par[a] = par[par[a]]
            a = par[a]
        return a
    for pc in per_cell:
        for _, _, kind, nid in pc["rows"]:
            if kind == "CABINET" and nid in cab and zone[nid] == zone[pc["cell"]]:
                par[find(pc["cell"])] = find(nid)
    # boxes stacked in the same column and zone (microwave opening over its drawer, door leaf
    # halves split by a shelf line) belong to the same cabinet
    gap = int(2.5 * ppi) + 4
    ids_ = list(cab)
    for i, a in enumerate(ids_):
        for b in ids_[i + 1:]:
            A, B = cab[a], cab[b]
            if zone[a] != zone[b]:
                continue
            ov = min(A["x1"], B["x1"]) - max(A["x0"], B["x0"])
            vgap = max(A["y0"], B["y0"]) - min(A["y1"], B["y1"])
            if ov >= 0.7 * min(A["x1"] - A["x0"], B["x1"] - B["x0"]) and vgap <= gap:
                par[find(a)] = find(b)
    groups = {}
    for cid in cab:
        groups.setdefault(find(cid), []).append(cid)

    units = []
    all_bounds = bounds
    for ids in groups.values():
        # wall cabinets take their joints from the chain above the elevation when there is one
        bounds = bounds_upper if (bounds_upper and zone[ids[0]] == "UPPER") else all_bounds
        gx0 = min(cab[i]["x0"] for i in ids)
        gx1 = max(cab[i]["x1"] for i in ids)
        edges = [cab[i]["x0"] for i in ids] + [cab[i]["x1"] for i in ids]
        splits = sorted({b for b in bounds if gx0 + 6 < b < gx1 - 6
                         and any(abs(e - b) <= snap for e in edges)})
        cuts = [gx0] + splits + [gx1]
        # every cell goes to the segment holding its centre (never dropped by a cut through it)
        seg_of = {i: max(j for j in range(len(cuts) - 1)
                         if cuts[j] <= (cab[i]["x0"] + cab[i]["x1"]) / 2 or j == 0) for i in ids}
        for j, (a, b) in enumerate(zip(cuts, cuts[1:])):
            members = [i for i in ids if seg_of[i] == j]
            if not members:
                continue
            ux0 = min(cab[i]["x0"] for i in members)
            ux1 = max(cab[i]["x1"] for i in members)
            # a cell running across a cabinet joint must not stretch this cabinet past the joint
            lim = int(C.TRIM_MAX_IN * ppi) + snap
            if j > 0:
                ux0 = max(ux0, a - lim)
            if j < len(cuts) - 2:
                ux1 = min(ux1, b + lim)
            uy0 = min(cab[i]["y0"] for i in members)
            uy1 = max(cab[i]["y1"] for i in members)
            if (ux1 - ux0) / ppi < 6 or (uy1 - uy0) / ppi < 6:   # strips, not cabinets
                continue
            # door stiles / scribes thinner than trim size are not cabinet cells: snap the box out
            # to the cabinet joint given by the dimension chain when one is that close
            near = int(C.TRIM_MAX_IN * ppi) + snap
            lb = [b for b in bounds if abs(b - ux0) <= near]
            rb = [b for b in bounds if abs(b - ux1) <= near]
            if lb:
                ux0 = min(lb, key=lambda b: abs(b - ux0))
            if rb:
                ux1 = min(rb, key=lambda b: abs(b - ux1))
            units.append({"cells": sorted(members), "zone": zone[members[0]],
                          "x0": ux0, "x1": ux1,
                          "y0": uy0, "y1": uy1})
    units.sort(key=lambda u: ({"UPPER": 0, "MID": 1, "BASE": 2}[u["zone"]], u["x0"]))
    for k, u in enumerate(units):
        u["cabinet_id"] = f"CAB-{k + 1:02d}"
    return units


def cabinet_sides(units, per_cell, snap=SNAP_PX, ppi=None):
    """One 'side' per cabinet end: at every height, the outermost row of that cabinet's own cells.
    A row may sit up to one trim width inside the cabinet edge (door stiles / scribes thinner than
    TRIM_MAX_IN are trim, not cabinet cells)."""
    from . import config as C
    tol = snap + 2 + (int(C.TRIM_MAX_IN * ppi) if ppi else 0)
    by_cell = {}
    for pc in per_cell:
        by_cell.setdefault((pc["cell"], pc["side"]), []).append(pc)
    sides = []
    for u in units:
        for side in ("left", "right"):
            edge = u["x0"] if side == "left" else u["x1"]
            best = {}
            for cid in u["cells"]:
                for pc in by_cell.get((cid, side), []):
                    for r in pc["rows"]:
                        if abs(r[0] - edge) > tol:
                            continue
                        cur = best.get(r[1])
                        if cur is None or (r[0] < cur[0] if side == "left" else r[0] > cur[0]):
                            best[r[1]] = r
            rows = list(best.values())
            if not rows:
                continue
            rows.sort(key=lambda r: r[1])
            sides.append({"side": side, "edge_x": edge, "zone": u["zone"], "cabinet_id": u["cabinet_id"],
                          "y0": rows[0][1], "y1": rows[-1][1], "rows": rows, "cells": u["cells"]})
    return sides


def cabinet_bottoms(units, lab, cells, ppi, snap=SNAP_PX):
    """Upper cabinets: look straight down from the bottom of each one. Open space below means the
    bottom is visible -> finished bottom (FE) needed. Adjacent uppers with visible bottoms form one
    run; one FE tag covers the run (that is how a continuous row of uppers is normally tagged)."""
    from . import config as C
    reach = int(C.NEIGHBOR_REACH_IN * ppi)
    results = []
    for u in units:
        if u["zone"] != "UPPER":
            continue
        own = set(u["cells"])
        counts = {}
        for x in range(u["x0"] + snap, u["x1"] - snap + 1, 2):
            y = u["y1"]
            for _ in range(reach):
                y += 1
                if y >= lab.shape[0]:
                    break
                k = int(lab[y, x])
                if not k or k in own or k not in cells or cells[k]["kind"] in ("TRIM", "BUBBLE"):
                    continue
                kind = cells[k]["kind"]
                kind = "OPEN" if kind == "OUTSIDE" else kind
                counts[kind] = counts.get(kind, 0) + 2
                break
        inch = {k: v / ppi for k, v in counts.items()}
        open_in = sum(v for k, v in inch.items() if k in C.BOTTOM_EXPOSED_KINDS)
        results.append({"unit": u, "below_in": {k: round(v, 1) for k, v in sorted(inch.items())},
                        "exposed": open_in >= C.EXPOSED_MIN_IN,
                        "below": max(inch, key=inch.get) if inch else "NONE"})

    runs, cur = [], []
    for r in sorted(results, key=lambda r: r["unit"]["x0"]):
        if cur and r["exposed"] and cur[-1]["exposed"] and \
                r["unit"]["x0"] - cur[-1]["unit"]["x1"] <= 3 * snap + 2 * C.TRIM_MAX_IN * ppi and \
                abs(r["unit"]["y1"] - cur[-1]["unit"]["y1"]) <= 2 * ppi:
            cur.append(r)
        else:
            if cur:
                runs.append(cur)
            cur = [r]
    if cur:
        runs.append(cur)

    out = []
    for grp in runs:
        us = [g["unit"] for g in grp]
        ids = [x["cabinet_id"] for x in us]
        exposed = grp[0]["exposed"]
        below = {}
        for g in grp:
            for k, v in g["below_in"].items():
                below[k] = round(below.get(k, 0) + v, 1)
        if exposed:
            ev = {"neighbor": "OPEN", "exposure": "EXPOSED", "expected_fe": "REQUIRED", "rule_ids": ["FE-10"],
                  "notes": [f"Bottom visible (open space below) - finished bottom needed for "
                            f"{', '.join(ids)}; one FE tag covers this run of uppers."]}
        else:
            what = grp[0]["below"]
            ev = {"neighbor": what, "exposure": "CONCEALED", "expected_fe": "NOT_REQUIRED",
                  "rule_ids": ["FE-10"], "notes": [f"Bottom not visible ({what.lower()} below)."]}
        ev["exposure_by_neighbor_in"] = below
        ey = max(x["y1"] for x in us)
        out.append({"side": "bottom", "cabinet_id": ids[0], "cabinet_ids": ids, "zone": "UPPER",
                    "x0": min(x["x0"] for x in us), "x1": max(x["x1"] for x in us),
                    "edge_y": ey, "edge_x": min(x["x0"] for x in us), "y0": ey, "y1": ey,
                    "rows": [], "cells": sorted(c for x in us for c in x["cells"]), "eval": ev})
    return out


def _carries_countertop(s, ink, ppi, floor_y):
    """End panel at counter height with a countertop line (grey 'by others' allowed) running from
    its top at least COUNTER_RUN_MIN_IN to one side, e.g. a PL-B leg panel under a solid-surface
    top with OPEN TO WALL below."""
    from . import config as C
    if ink is None:
        return False
    top_aff = (floor_y - s["y0"]) / ppi
    lo, hi = C.COUNTER_PANEL_TOP_AFF_IN
    if not lo <= top_aff <= hi:
        return False
    run = int(C.COUNTER_RUN_MIN_IN * ppi)
    rows = ink[max(0, s["y0"] - 3):s["y0"] + 4]
    left = rows[:, max(0, s["x0"] - run):s["x0"]]
    right = rows[:, s["x1"] + 1:s["x1"] + 1 + run]
    return any(b.shape[1] >= run and ((b > 0).mean(axis=1) >= 0.9).any() for b in (left, right))


def _stands_alone(s, strips, cells, reach):
    """No other panel strip and no cabinet box within reach of either face: a lone leg panel, not
    the double-line end of a cabinet drawn as several strips."""
    def near(o):
        return (min(o["y1"], s["y1"]) > max(o["y0"], s["y0"])
                and o["x0"] - reach <= s["x1"] and o["x1"] + reach >= s["x0"])
    return (not any(near(o) for o in strips if o is not s)
            and not any(c["kind"] == "CABINET" and near(c) for c in cells.values()))


def _runs_past_cabinet(s, cells, ppi, side):
    """The strip runs more than 12" past every cabinet box beside it (on `side`): not just the
    double-line end of that box but an end panel carrying on, e.g. down to the floor."""
    from . import config as C
    lim = C.LEG_PAST_CABINET_IN * ppi
    near = 4 * ppi
    beside = [c for c in cells.values() if c["kind"] == "CABINET"
              and min(c["y1"], s["y1"]) > max(c["y0"], s["y0"])
              and ((side == "right" and 0 <= c["x0"] - s["x1"] <= near)
                   or (side == "left" and 0 <= s["x0"] - c["x1"] <= near))]
    return bool(beside) and all(s["y1"] - c["y1"] > lim or c["y0"] - s["y0"] > lim for c in beside)         and s["y1"] - max(c["y1"] for c in beside) > lim


def _covered(s, side, runs):
    """A face of strip s already checked by one of these runs (same edge, overlapping height)."""
    return any(r["side"] != side and min(r["y1"], s["y1"]) > max(r["y0"], s["y0"])
               and s["x0"] - 3 <= r["edge_x"] <= s["x1"] + 3 for r in runs)


def free_panels(strips, lab, cells, ppi, floor_y, cont, black, ink=None, covered=()):
    """Finished panels standing on their own (e.g. a 1" refrigerator end panel between the fridge and
    the next appliance) are millwork too: each face that sees open space or equipment needs FE.
    A strip with a cabinet box right beside it is just that cabinet's own end (checked with the
    cabinet); grey strips are 'by others' (e.g. a solid-surface waterfall)."""
    from . import config as C
    from .sides import _neighbor
    reach = int(C.NEIGHBOR_REACH_IN * ppi)
    units, runs = [], []
    for s in strips:
        lines = black[s["y0"]:s["y1"] + 1, max(0, s["x0"] - 1):s["x1"] + 2]
        if (lines > 0).any(axis=1).mean() < 0.5:
            continue                                   # grey: by others
        # an end panel stands under the cabinet it carries (e.g. floor to the cabinet over the
        # fridge); a double line with no cabinet on top is a wall return / wall face
        # or it is the side panel of a unit beside it that carries on well past the cabinet box (a
        # tall unit's end panel running down to the floor past an open shelf / OPEN TO WALL)
        if not any(c["kind"] == "CABINET" and c["x0"] - 2 <= s["x1"] and c["x1"] + 2 >= s["x0"]
                   and 0 <= s["y0"] - c["y1"] <= 3 * ppi + 3 for c in cells.values())                 and not (_carries_countertop(s, ink, ppi, floor_y) and _stands_alone(s, strips, cells, reach))                 and not any(_runs_past_cabinet(s, cells, ppi, sd) for sd in ("left", "right")):
            continue
        others = [o for o in strips if o is not s]
        rows = {"left": [], "right": []}
        for y in range(s["y0"], s["y1"] + 1):
            for side, ex, step in (("left", s["x0"], -1), ("right", s["x1"], 1)):
                kind, nid = _neighbor(lab, cells, 0, ex, y, step, reach, cont, others)
                if kind is not None:
                    rows[side].append((ex, y, kind, nid))
        faces = ("left", "right")
        cab_side = [sd for sd in rows
                    if sum(r[2] == "CABINET" for r in rows[sd]) >= 0.3 * max(len(rows[sd]), 1)]
        if cab_side:
            # the end panel of the cabinet beside it. Checked with that cabinet - unless the panel
            # runs on well past it (a leg down to the floor) with open space behind it there (e.g.
            # OPEN TO WALL under the unit): its outer face along that stretch is seen from the room
            inner = cab_side[0]
            outer = "left" if inner == "right" else "right"
            if len(cab_side) > 1 or not _runs_past_cabinet(s, cells, ppi, inner):
                continue
            # only the leg below the cabinet box (above it is the unit's own top / filler)
            cab_bottom = max((r[1] for r in rows[inner] if r[2] == "CABINET"), default=s["y0"])
            open_y = {r[1] for r in rows[inner] if r[1] > cab_bottom
                      and r[2] in ("OPEN", "EQUIPMENT_REMOVABLE", "EQUIPMENT_PERMANENT")}
            rows[outer] = [r for r in rows[outer] if r[1] in open_y]
            # the inner face is seen through the opening under the cabinet too, unless that face
            # is already checked as an end panel over a knee space (open_below_sides)
            rows[inner] = [r for r in rows[inner] if r[1] in open_y]
            faces = tuple(sd for sd in (outer, inner) if len(rows[sd]) >= C.LEG_EXPOSED_MIN_IN * ppi
                          and not (sd == inner and _covered(s, sd, covered)))
            if not faces:
                continue
        elif not rows["left"] or not rows["right"]:
            continue
        uid = f"PNL-{len(units) + 1:02d}"
        box = {"x0": s["x0"], "y0": s["y0"], "x1": s["x1"], "y1": s["y1"]}
        zone = zone_of(box, floor_y, ppi)
        units.append({"cabinet_id": uid, "kind": "PANEL", "zone": zone, **box, "cells": []})
        for side in faces:
            rr = rows[side]
            runs.append({"side": side, "edge_x": rr[0][0], "zone": zone, "cabinet_id": uid,
                         "label": f"{uid} finished panel {side} face",
                         "y0": rr[0][1], "y1": rr[-1][1], "rows": rr, "cells": []})
    return units, runs


def open_below_sides(units, lab, cells, ppi, cont, strips):
    """Open space under a cabinet (e.g. 'OPEN TO WALL' below a floating vanity / sink base) between
    the run's own end panels running down to the floor: the inner faces of those end panels are
    seen through the opening -> FE on each. Only at the run's outer ends (equipment / open beyond);
    an opening between two cabinets is checked as those cabinets' own ends."""
    from . import config as C
    from .sides import _neighbor
    reach = int(C.NEIGHBOR_REACH_IN * ppi)
    cab = [u for u in units if u.get("kind", "CABINET") == "CABINET" and u["zone"] != "UPPER"]
    out_units, runs = [], []
    for c in cells.values():
        if not (c["kind"] == "OPEN" and c.get("knee_space")):
            continue
        w = c["x1"] - c["x0"]
        above = [u for u in cab if min(u["x1"], c["x1"]) - max(u["x0"], c["x0"]) > 0
                 and -2 <= c["y0"] - u["y1"] <= 4 * ppi]
        if sum(min(u["x1"], c["x1"]) - max(u["x0"], c["x0"]) for u in above) < 0.8 * w:
            continue
        uid = f"OPN-{len(out_units) + 1:02d}"
        made = []
        for side, ex, step in (("left", c["x0"], -1), ("right", c["x1"], 1)):
            beyond = []
            for y in range(c["y0"], c["y1"] + 1):
                kind, nid = _neighbor(lab, cells, c["id"], ex, y, step, reach, cont, strips)
                if kind is not None:
                    beyond.append(kind)
            if not beyond or sum(k == "CABINET" for k in beyond) >= 0.3 * len(beyond):
                continue                               # another cabinet there: its own end is checked
            owner = min(above, key=lambda u: u["x0"]) if side == "left" else max(above, key=lambda u: u["x1"])
            rows = [(ex, y, "OPEN", c["id"]) for y in range(c["y0"], c["y1"] + 1)]
            made.append({"side": side, "edge_x": ex, "zone": owner["zone"], "cabinet_id": uid,
                         "label": f"{owner['cabinet_id']} end panel inner face (open below)",
                         "y0": c["y0"], "y1": c["y1"], "rows": rows, "cells": []})
        if made:
            out_units.append({"cabinet_id": uid, "kind": "OPEN_BELOW", "zone": made[0]["zone"],
                              "x0": c["x0"], "y0": c["y0"], "x1": c["x1"], "y1": c["y1"], "cells": []})
            runs += made
    return out_units, runs



def deeper_unit_sides(runs, units, cells, strips, floor_y, ppi):
    """A unit whose own end panel stands on the floor is full depth (e.g. a tall unit over an open
    knee space). Above where that panel stops, its side faces the shallower wall-hung (UPPER)
    cabinets beside it and stands proud of them: those rows are exposed ('DEPTH')."""
    from .sides import zone_of
    near = 10
    for run in runs:
        u = next((x for x in units if x["cabinet_id"] == run["cabinet_id"]), None)
        if not u or u.get("kind", "CABINET") != "CABINET":
            continue
        ex = run["edge_x"]
        leg = [st for st in strips if not st.get("grey") and st["y1"] >= floor_y - 2 * ppi
               and st["y0"] > run["y0"] and st["y0"] <= run["y1"]
               and (abs(st["x1"] - ex) <= near if run["side"] == "left" else abs(st["x0"] - ex) <= near)]
        # the leg belongs to this unit only if the unit carries on down beside it (a cabinet box or a
        # knee space under the unit, on the unit's side of the panel)
        def owns(st):
            return any((c["kind"] == "CABINET" or c.get("knee_space")) and c["y0"] >= run["y1"] - 2
                       and min(c["y1"], st["y1"]) > max(c["y0"], st["y0"])
                       and (0 <= c["x0"] - st["x1"] <= near if run["side"] == "left"
                            else 0 <= st["x0"] - c["x1"] <= near)
                       for c in cells.values())
        leg = [st for st in leg if owns(st)]
        if not leg:
            continue
        top = min(st["y0"] for st in leg)
        new = []
        for (x, y, kind, nid) in run["rows"]:
            if (kind == "CABINET" and y < top - 2 and nid in cells
                    and zone_of(cells[nid], floor_y, ppi) == "UPPER"):
                kind = "DEPTH"
            new.append((x, y, kind, nid))
        run["rows"] = new
