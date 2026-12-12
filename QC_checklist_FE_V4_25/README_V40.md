# FE V4.0 - generalized end-exposure resolver

V4.0 keeps the V3.2.3 geometry, FE-tag and toe-kick passes, and adds one new decision step
(`fe_qc/resolve_v40.py`) that re-decides every cabinet end the geometry pass could not settle.
It uses only drawing-independent evidence from the native PDF (vector lines + text), in real
inches via the sheet scale. No project names, coordinates or sizes are hard-coded.

## What changed

| Area | V3.2.3 | V4.0 |
|---|---|---|
| Door lines inside a run | often read as cabinet ends -> false "FE NEEDED" on continuous uppers | box top/bottom line continues past the edge, or door-swing marks continue -> joint, no FE |
| Ends against a wall with a 1-1/8" to 1-1/4" filler | REVIEW (WALL_CANDIDATE / UNKNOWN) | wall line found within the filler gap -> hidden, PASS |
| Glazing / window / CLR / wall break next to an end | not distinguished from a wall | exposed, FE required |
| Knee space ("OPEN TO WALL", "BY OTHERS") framed by countertop lines | could look like a box | note inside the opening keeps it exposed |
| Misread scale (e.g. 87.75 px/in on a 1:24 sheet) | no cabinets found | weakly supported scale (< 3 dims agree) more than 30% off the title scale is replaced by the title scale |
| Misspelled view titles ("ELEVTION") | view UNTITLED | accepted as ELEVATION |

Every resolved end carries a note starting `V4.0:` with the reason, and the full evidence is in
`detail.v40_sides` of the JSON (box continuity, door marks, wall gap, wall break, notes found).

## Decision table (resolve_v40.decide)

| Earlier pass said | Evidence | V4.0 decision |
|---|---|---|
| OPEN, base / tall | any | exposed - FE required |
| OPEN, upper | box or door continues, or wall line within 2.75" | hidden |
| UNKNOWN | box or door continues | hidden (cabinet) |
| UNKNOWN, base / upper | wall line within 2.75" | hidden (wall) |
| UNKNOWN | nothing closes the end | exposed |
| WALL_CANDIDATE / WALL | any | hidden |
| any "hidden" decision | glazing / window, CLR dimension over the gap, or wall break on the line | exposed instead |
| CONTINUATION | - | VERIFY (check the referenced sheet) |
| EQUIPMENT (appliance / by others) | - | unchanged from earlier pass (exposed) |

Settings are in `fe_qc/config.py` under "V4.0 generalized end-exposure resolver".

## Validation (50 sheets, 2 projects)

Ground truth = FE tags in the original sheet that were removed in the noFE copy.
Run with `tools/score_fe.py` (see below).

| | V3.2.3 | V4.0 |
|---|---|---|
| Set A (test1-42, 76 true FE): caught as FAIL | 69 (91%) | **73 (96%)** |
| Set A false FAILs | 9 | **3** |
| Set A ends with true FE missed while a cabinet was found | 0 | 0 |
| Set A originals (with FE) ending PASS | 4 / 42 | **14 / 42** |
| Set B (test43-50, 730 Stanyan, 17 true FE): caught as FAIL | 10 (59%) | **11 (65%)** |
| Set B false FAILs | 20 | **3** |
| Set B missed (no cabinet found / wrong decision) | 5 / 0 | 3 / 3 |

Note: Set B was also used while designing the decision table, so it is not an independent
hold-out. Test the next new project before relying on these numbers.

## Known limitations

- **Refrigerator / equipment enclosure lines** look exactly like a room wall 1-1/4" away (test49):
  ends beside them are judged hidden. Needs plan-view or schedule reading to fix.
- **End panels at backsplash height** next to furniture by others (test44) and an upper beside an
  open shelf unit (test46) are not detected as cabinets, so their FE is not checked.
- **test47 right tall end** against a 1/3" line: judged hidden, original shows FE.
- Raster-only (scanned) sheets do not get the V4.0 step - it needs native PDF vectors.
- Most originals still end overall REVIEW because of "unconfirmed cabinet candidates" and toe-kick
  strips that cannot be found; those are separate from end exposure.

## Testing a new project

```powershell
# 1. run both copies of every sheet
Get-ChildItem samples\noFE\*.pdf  | % { py run_qc.py $_.FullName --out out\noFE }
Get-ChildItem samples\withFE\*.pdf | % { py run_qc.py $_.FullName --out out\withFE }
# 2. score (originals named testN.pdf, FE-removed copies testN_*.pdf)
py tools\score_fe.py samples\withFE samples\noFE out\noFE out\withFE out\score
```

`out\score\score_summary.csv` gives per-sheet caught / missed / false FAIL counts and
`*_score.jpg` overlays (green = true FE location, red = FAIL edge, orange = REVIEW edge).

---

# V4.1 changes (on top of V4.0)

| Issue | V4.0 | V4.1 |
|---|---|---|
| Tall cabinet drawn as an upper section sitting on a lower section (test47) | each section checked separately: duplicate "FE NEEDED" on the upper part | the two sections are one tall side: one FE check, a tag on either section satisfies it, a missing FE is reported once (on the lower section) |
| Thin line 0.3" beside a tall cabinet that stops at the cabinet top (test47 right end) | taken as a wall -> missed FE | a line only counts as a wall if it rises at least 1" above the top of the whole stacked unit |
| Door-sized pieces shown as separate cabinets (test48 boxes) | one box per door, some cabinets unboxed | pieces joined across door/joint lines unless a dimension-string tick marks a cabinet boundary there; gaps are closed up to the tick; unconfirmed candidates now inside a cabinet no longer raise REVIEW |
| Full-height end panels (WV-A) spanning the backsplash gap (test49) | not modelled: FE tags at backsplash height unmatched, base end beside the panel falsely flagged | panel detected (two lines 0.4-1.6" apart at the run end, crossing the backsplash gap). Inner face -> FE required. Outer face -> FE required unless a wall is within the filler gap or the outer line is the room wall (rises 6"+ above the wall cabinets). Cabinet ends against the panel need no FE |

Code: `fe_qc/resolve_v40.py` (`merge_stacks`, `merge_units`, `end_panels`), hooked in `fe_qc/pipeline.py`.

Tested on test47 and test49 only (with and without FE):

| Sheet | FE in original | V4.1 on noFE copy | V4.1 on original |
|---|---|---|---|
| test47 | 4 | 4 FAIL, at the 4 tall sides | all sides PASS (sheet REVIEW: 1 unconfirmed candidate) |
| test49 | 3 | 3 FAIL, on the 3 panel faces | PASS |

The full 50-sheet regression has NOT been rerun for V4.1 - run `tools/score_fe.py` before relying on it.
