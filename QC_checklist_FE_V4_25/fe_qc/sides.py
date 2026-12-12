"""Steps 3-4: walk every cabinet edge row by row, find what is across it, decide exposure and the
expected FE (rules FE-01 ... FE-09)."""
import re
from collections import Counter
from . import config as C

EXPOSED_KINDS = ("OPEN", "EQUIPMENT_REMOVABLE", "EQUIPMENT_PERMANENT", "DEPTH", "UNKNOWN")
CONCEALING_KINDS = ("CABINET", "PANEL", "WALL")
SKIP_KINDS = ("TRIM", "BUBBLE")


def continuation_xs(texts):
    pats = [re.compile(p) for p in C.CONTINUATION_PATTERNS]
    return [t for t in texts if any(p.search(t.text.upper()) for p in pats)]


def equipment_texts(texts):
    """Equipment labels (11-31A BY OTHERS, REF, DW ...) with the kind each one names."""
    out = []
    for t in texts:
        u = t.text.upper().strip()
        if re.match(C.SHEET_REF_PATTERN, u):
            continue                                   # MW6.4 in a callout bubble: a sheet ref, not a microwave
        if any(re.search(p, u) for p in C.PERMANENT_EQUIPMENT_PATTERNS):
            out.append((t, "EQUIPMENT_PERMANENT"))
        elif any(re.search(p, u) for p in C.REMOVABLE_EQUIPMENT_PATTERNS) and not re.search(r"FIXED", u):
            out.append((t, "EQUIPMENT_REMOVABLE"))
    return out


def _labelled_equipment(lab, cells, cid, x_edge, step, reach, equip):
    """Open / outside space beside a cabinet end whose outline is not closed (e.g. an appliance by
    others under a grey countertop): an equipment label in that space, level with the cabinet and
    with no cabinet box between, names what stands there."""
    if not equip or cid not in cells:
        return None
    c = cells[cid]
    lim = int(C.EQUIP_LABEL_REACH_IN * reach / C.NEIGHBOR_REACH_IN)
    for t, kind in equip:
        if not (c["y0"] <= t.cy <= c["y1"]):
            continue
        near = t.x0 if step > 0 else t.x1
        if not (0 < (near - x_edge) * step <= lim):
            continue
        row = lab[int(t.cy), min(x_edge, int(near)):max(x_edge, int(near)) + 1]
        if any(cells[k]["kind"] == "CABINET" for k in set(row.tolist()) if k and k != cid and k in cells):
            continue
        return kind
    return None


def _neighbor(lab, cells, cid, x_start, y, step, reach, cont_texts, strips=(), equip=()):
    x = x_start
    for _ in range(reach):
        x += step
        if not (0 <= x < lab.shape[1]):
            break
        strip = next((p for p in strips if p["x0"] < x < p["x1"] and p["y0"] <= y <= p["y1"]), None)
        own_end = False
        if strip and cid in cells:
            ppi_ = reach / C.NEIGHBOR_REACH_IN
            c = cells[cid]
            own_end = strip["y0"] >= c["y0"] - 12 * ppi_ and strip["y1"] <= c["y1"] + 12 * ppi_
            # a double line that starts inside the cabinet's own box is its own edge / stile
            own_end = own_end or (strip["x0"] <= x_start if step > 0 else strip["x1"] >= x_start)
            # a grey strip is a panel by others covering the end (waterfall), never our own end line
            own_end = own_end and not strip.get("grey")
        if strip and not own_end:
            return "PANEL", None       # finished panel running past the cabinet (e.g. fridge panel)
        if strip:
            # look just past the strip: open space there means the strip is only the double line of
            # this cabinet's own end (e.g. beside a knee space) - the end is exposed
            xx = strip["x1"] + 1 if step > 0 else strip["x0"] - 1
            for _ in range(reach):
                if not (0 <= xx < lab.shape[1]):
                    break
                k = int(lab[y, xx])
                if k and k != cid and k in cells and cells[k]["kind"] not in SKIP_KINDS:
                    if cells[k]["kind"] in ("OPEN", "OUTSIDE"):
                        eq = _labelled_equipment(lab, cells, cid, x_start, step, reach, equip)
                        if eq:
                            return eq, k
                    if cells[k]["kind"] in ("OPEN", "EQUIPMENT_REMOVABLE", "EQUIPMENT_PERMANENT"):
                        return cells[k]["kind"], k
                    break
                xx += step
            return "PANEL", None
        k = int(lab[y, x])
        if k == 0 or k == cid or k not in cells:
            continue
        kind = cells[k]["kind"]
        if kind in SKIP_KINDS:
            continue
        if kind == "OUTSIDE":
            if any(abs(t.cx - x) < 80 for t in cont_texts):
                return "CONTINUATION", k
            kind = "OPEN"
        if kind == "OPEN":
            eq = _labelled_equipment(lab, cells, cid, x_start, step, reach, equip)
            if eq:
                return eq, k
        if kind == "OPEN" and _narrow_wall_gap(lab, k, x, y, step, reach / C.NEIGHBOR_REACH_IN):
            return "WALL", k
        return kind, k
    return None, None  # only linework within reach (row runs along a line) - row not usable


def _narrow_wall_gap(lab, k, x, y, step, ppi):
    """Space beside a cabinet end that is only a narrow gap (< WALL_GAP_MAX_IN) whose far side is a
    line running full height (>= WALL_LINE_MIN_IN up and down through this row): a wall return /
    reveal / scribe strip - the wall covers the end. Real open space is wider than that."""
    xx = x
    lim = int(C.WALL_GAP_MAX_IN * ppi)
    for _ in range(lim):
        xx += step
        if not (0 <= xx < lab.shape[1]):
            return False
        if lab[y, xx] != k:
            break
    else:
        return False                     # gap wider than a wall return: open space
    # far side: a barrier column (line) through this row, long enough to be a wall face
    col = lab[:, max(0, xx - 1):xx + 2]
    line = (col == 0).any(axis=1)
    need = int(C.WALL_LINE_MIN_IN * ppi)
    up = y
    while up > 0 and line[up - 1]:
        up -= 1
    dn = y
    while dn < len(line) - 1 and line[dn + 1]:
        dn += 1
    return line[y] and (dn - up) >= need


def side_rows(lab, cells, ppi, cont_texts, strips=(), equip=(), strict=False):
    """For every cabinet cell and side: list of (edge_x, y, neighbour_kind, neighbour_id)."""
    reach = int(C.NEIGHBOR_REACH_IN * ppi)
    out = []
    for cid, c in cells.items():
        if c["kind"] != "CABINET":
            continue
        for side, step in (("left", -1), ("right", 1)):
            rows = []
            for y in range(c["y0"], c["y1"] + 1):
                xs = (lab[y, c["x0"]:c["x1"] + 1] == cid).nonzero()[0]
                if not len(xs):
                    continue
                ex = c["x0"] + (xs[0] if side == "left" else xs[-1])
                from .end_v22 import neighbor
                kind, nid = (neighbor if strict else _neighbor)(lab, cells, cid, ex, y, step, reach, cont_texts, strips, equip)
                if kind is None:
                    continue
                rows.append((int(ex), y, kind, nid))
            if rows:
                out.append({"cell": cid, "side": side, "rows": rows})
    return out


def zone_of(cell, floor_y, ppi):
    """Height zone of a cabinet box by its centre: BASE / MID / UPPER (bands in config)."""
    aff = (floor_y - (cell["y0"] + cell["y1"]) / 2) / ppi
    lo, hi = C.ZONE_SPLIT_AFF_IN
    if (floor_y - cell["y1"]) / ppi >= C.UPPER_MIN_BOTTOM_AFF_IN:
        return "UPPER"          # e.g. lower pane of a glass upper door, split off by a shelf line
    return "BASE" if aff < lo else ("MID" if aff < hi else "UPPER")


def build_runs(per_cell, cells, ppi, floor_y):
    """Join cabinet cells stacked along the same edge into runs. A run breaks at a real gap
    (> trim size) and where the height zone changes, so base, mid (e.g. microwave cabinet) and
    upper boxes of a tall column each need their own FE."""
    groups = {}
    for pc in per_cell:
        ex = Counter(r[0] for r in pc["rows"]).most_common(1)[0][0]
        key = (pc["side"], ex)
        match = next((k for k in groups if k[0] == pc["side"] and abs(k[1] - ex) <= 4), key)
        groups.setdefault(match, []).append(pc)
    runs = []
    gap_px = int(C.TRIM_MAX_IN * ppi) + 3
    for (side, ex), pcs in groups.items():
        rows = sorted((r for pc in pcs for r in pc["rows"]), key=lambda r: r[1])
        cell_of = {}
        for pc in pcs:
            for r in pc["rows"]:
                cell_of[r[1]] = pc["cell"]
        zone = lambda r: zone_of(cells[cell_of[r[1]]], floor_y, ppi)
        cur = [rows[0]]
        for r in rows[1:]:
            if r[1] - cur[-1][1] <= gap_px and zone(r) == zone(cur[-1]):
                cur.append(r)
            else:
                runs.append(_mk_run(side, ex, cur, cell_of, zone(cur[-1])))
                cur = [r]
        runs.append(_mk_run(side, ex, cur, cell_of, zone(cur[-1])))
    return runs


def _mk_run(side, ex, rows, cell_of, zone):
    return {"side": side, "edge_x": ex, "zone": zone, "y0": rows[0][1], "y1": rows[-1][1], "rows": rows,
            "cells": sorted({cell_of[r[1]] for r in rows})}


def evaluate_run(run, cells, ppi, floor_y):
    """The three FE rules for one cabinet end:
       1. open space beside it            -> FE needed
       2. wall / another cabinet / panel  -> no FE needed (also when the run continues in another view)
       3. equipment beside it             -> FE needed
    Anything unidentified beside it -> verify."""
    tot = Counter(kind for _, _, kind, _ in run["rows"])
    inch = {k: v / ppi for k, v in tot.items()}
    length = (run["y1"] - run["y0"] + 1) / ppi
    side = run["side"]
    r = {"exposure_by_neighbor_in": {k: round(v, 1) for k, v in sorted(inch.items())},
         "rule_ids": [], "notes": []}
    need = {k: v for k, v in inch.items() if k in ("OPEN", "EQUIPMENT_REMOVABLE", "EQUIPMENT_PERMANENT", "DEPTH")}
    need_len = sum(need.values())
    unknown = inch.get("UNKNOWN", 0)

    if need_len >= C.EXPOSED_MIN_IN:
        dom = max(need, key=need.get)
        rid = {"OPEN": "FE-01" if side == "left" else "FE-02",
               "EQUIPMENT_REMOVABLE": "FE-07", "EQUIPMENT_PERMANENT": "FE-08", "DEPTH": "FE-11"}[dom]
        r["rule_ids"].append(rid)
        partial = need_len < length - C.EXPOSED_MIN_IN
        if partial:
            r["rule_ids"].append("FE-09")
            r["notes"].append(f"Partly exposed: {need_len:.1f} in of {length:.1f} in.")
        if dom.startswith("EQUIPMENT"):
            labels = sorted({cells[n]["text"] for _, _, k, n in run["rows"]
                             if k == dom and n in cells and cells[n]["text"]})
            r["notes"].append("Equipment beside this end" + (f": {', '.join(labels)[:80]}." if labels else "."))
        elif dom == "DEPTH":
            r["notes"].append("Full-depth unit: side stands proud of the shallower wall cabinets beside it.")
        else:
            r["notes"].append("Open space beside this end.")
        r.update(neighbor=dom, exposure="PARTIAL" if partial else "EXPOSED", expected_fe="REQUIRED")
        return r
    if unknown >= C.EXPOSED_MIN_IN:
        r.update(neighbor="UNKNOWN", exposure="VERIFY", expected_fe="VERIFY", rule_ids=["FE-09"])
        r["notes"].append("Could not identify what is beside this end - check manually.")
        return r

    conceal = {k: v for k, v in inch.items() if k in ("WALL", "CABINET", "PANEL", "CONTINUATION")}
    dom = max(conceal, key=conceal.get) if conceal else "CABINET"
    r.update(neighbor=dom, exposure="CONCEALED", expected_fe="NOT_REQUIRED",
             rule_ids=["FE-05" if dom == "WALL" else "FE-06"])
    r["notes"].append({"WALL": "Wall beside this end.", "CABINET": "Another cabinet beside this end.",
                       "PANEL": "Finished panel beside this end.",
                       "CONTINUATION": "Cabinet run continues in the referenced view."}[dom])
    return r


def tier_of(y0, y1, floor_y, ppi):
    bottom = (floor_y - y1) / ppi
    top = (floor_y - y0) / ppi
    if bottom <= 8:
        return "TALL" if top >= 60 else "BASE"
    return "UPPER"
