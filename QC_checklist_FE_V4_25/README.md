# FE V4.1 generalized end-exposure resolver

See README_V40.md (V4.0 and V4.1 sections) for what changed, the decision table and validation results.

# Finished End (FE) QC checker

Checks millwork shop-drawing **elevations** (images or scans) for Finished End callouts. It finds
every exposed cabinet side and confirms an `FE` tag is drawn there.

**Free, offline, open source only.** RapidOCR runs the PaddleOCR models (Apache-2.0) through ONNX
Runtime; OpenCV handles all geometry. It calls no paid API or hosted model, nothing leaves the
machine, and every run on the same drawing gives the same result.

## How to run (step by step)

### 1. Install Python (one time)

You need Python 3.10 or newer. Check it in PowerShell:

```powershell
py --version
```

If that fails, install Python from https://www.python.org/downloads/ and tick **"Add python.exe to PATH"** in the installer.

### 2. Open PowerShell in the project folder

```powershell
cd D:\Codebase\nandhini\claude\QC_checklist_FE
```

### 3. Install the libraries (one time)

```powershell
py -m pip install -r requirements.txt
```

This installs only free, open-source packages: numpy, OpenCV, RapidOCR, ONNX Runtime, and PyMuPDF (for PDFs).
The first run downloads the OCR model files (a few MB), and they are cached after that. Later runs work offline.

### 4. Check one drawing

Copy the drawing (PNG, JPG or PDF) into the `samples` folder (any folder works), then run:

```powershell
py run_qc.py samples\classroom_FE.png
```

The terminal prints the overall result and one line per cabinet, for example:

```
Overall: FAIL  ->  output\classroom_FE_fe_qc.json
  sides_checked=38, N/A=0, INFO=0, PASS=34, WARNING=0, REVIEW=0, FAIL=4, cabinets=19
  [V1] ELEVATION WEST - FLEX CLASSROOM 6121  scale=3.583 px/in (dimension_text (11/19 dims agree))
    CAB-04 UPPER  36.6" wide @  117.5"  PASS
    CAB-05 UPPER  23.4" wide @  154.1"  FAIL
        left  : OPEN                expected=REQUIRED     FE=-  FAIL
```

`FAIL` under a cabinet means that end needs an FE tag and the drawing has none. A
`scale=` note that says `dimension_text` means the sizes were measured from the drawing's own dimensions.

### 5. Look at the results

Open the `output` folder. For a drawing named `classroom_FE.png` you get:

| File | What it is |
|---|---|
| `classroom_FE_p1_markup.png` | **Open this one first.** The drawing with red "FE NEEDED" clouds where an FE is missing |
| `classroom_FE_fe_qc.json` | Full result for every cabinet end (for reports or other tools) |
| `classroom_FE_p1_qc.png` | Debug image: what the tool took as cabinet, open space, wall or equipment |

If a mark looks wrong, open the `_p1_qc.png` debug image to see which area was misread.

### 6. Check a whole folder of drawings

```powershell
Get-ChildItem samples -Include *.png,*.jpg,*.pdf -Recurse | ForEach-Object { py run_qc.py $_.FullName }
```

### 7. Run the regression tests (after any code change)

```powershell
py run_tests.py
```

It ends with `ALL TESTS PASSED` when every sample drawing still gives its expected FE marks.

### Troubleshooting

| Problem | Fix |
|---|---|
| `py` is not recognised | Install Python with "Add to PATH" ticked, or use `python` instead of `py` |
| `ModuleNotFoundError` | Run step 3 again |
| `scale=... (fallback_config)` in the output | The dimension numbers could not be read, so sizes may be off. Use a sharper scan (300 dpi or more) |
| Marks in the wrong places | Check the `_p1_qc.png` debug image and send the drawing with the right places circled |

### Command options

| Option | Effect |
|---|---|
| `--out <folder>` | output folder (default `output/`) |
| `--all-sides` | also print concealed sides that passed |
| `--no-ocr-dump` | leave the raw OCR text out of the JSON |

Outputs:
- **`<name>_p1_markup.png`: reviewer redline.** This is the drawing (2× size) with:
  - a blue outline and ID (`CAB-01` …) on every detected cabinet, so you can check cabinet detection first
  - a red cloud and **FE NEEDED** on a cabinet end that has open space or equipment beside it but no FE tag
  - an orange **VERIFY FE** where the item beside an end could not be identified
  - a green ring on every FE tag that is correct

  Ends with a wall, another cabinet, a panel or a continuation line beside them get no mark (no FE needed).
- `<name>_fe_qc.json`: the full QC result (see "Output" below)
- `<name>_p1_qc.png`: debug image. Cells are tinted by type (cabinet, open, equipment, wall),
  checked sides are coloured by status, and FE tags are boxed and linked to the side they were
  matched to.

The exit code is 0 for PASS or N/A and 1 otherwise. PNG, JPG and PDF all work (PDF pages are rendered with `pymupdf`).

## Test

```powershell
py run_tests.py
```

Runs every drawing in `samples/` and checks the expected result:

| Sample | What it tests | Expected |
|---|---|---|
| `elevation_north_breakout_122.png` | single base cabinet, open both sides | PASS (FE-01/02/03) |
| `test_missing_right_FE.png` | right FE erased | FAIL right |
| `test_left_wall.png` | wall drawn tight to the left side, left FE removed | PASS (left = WALL, FE-05) |
| `elevation_east_break_room_115.png` | uppers, tall column, fridge, built-in microwave, continuation line | PASS (11 cabinets) |
| `test_break_room_missing_base_FE.png` | base FE beside the fridge erased | FAIL base-left |
| `test_break_room_missing_mw_FE.png` | FE right of the microwave cabinet erased | FAIL mid-right |
| `nurse_1111_elevation.png` | glass-door uppers, fraction dimensions, side section cuts, knee space under sink, no FE | FAIL: left ends (upper + base), both ends beside the knee space |
| `classroom_FE.png` | tall / stacked cabinets, 35 11/16" fraction dims, knee space, wall finish beside a tall cabinet | FAIL: tall cabinet left end beside wall finish (upper + mid part), both ends beside the knee space |
| `break_room_elevation.png` | section bubble line through a 24" opening, another view's title above | FAIL: upper left end, sink base both ends, cabinet beside the opening; no FE on bubble lines |
| `bw_conference_FE.png` | TV on wall paneling with section bubbles (MW14), "EQUIPMENT BY OTHERS" beside the base run | FAIL: base right end beside the equipment only |
| `lobby_108_FE.png` | wall drawn as a thin grey line with a small gap to the cabinet, "EQUIPMENT BY OTHERS" between runs | FAIL: the two ends beside the equipment only; left end beside the wall gets no FE |
| `community_room_FE.png` | low-res (882 px) drawing, reviewer-corrected: tall pantry split only by shelf marks, fridge end panel, open-to-wall space under the sink base, 11-31x appliances, hood and tile wall, waterfall by others | PASS (every FE found) |
| `community_room_without_FE.png` | same drawing with the FE tags removed | FAIL: exactly the 9 FE places of the corrected drawing |
| `community_1_without_fe.png` | higher-res crop of the community room: bubbles cut off by the sheet top, 4" toe-kick label beside the floor, H-7.1 hardware tags, 11-31A under a grey countertop | FAIL: the 9 confirmed FE places (reviewer count 10 - to confirm) |
| `alcove_264_without_fe.png` | side unit beyond the VIF wall, 1 1/2" leg panels under a FIXED shelf box with OPEN TO WALL between, MW6.4 bubbles | FAIL: both faces of both leg panels + base right end (5) |
| `alcove_without_fe.png` | vertical dimensions and wall section beside the elevation (beyond the 144" VIF dimension), grey carts EQS0110 / BIN0173 on a WP-P1 wall, FIXED shelf, full-depth unit on leg panels over OPEN TO WALL | FAIL: exactly the 5 FE places marked by the reviewer |
| `med_prep_without_fe.png` | 24" clearance holding EQ-1 BY OTHERS beside the base, OPEN TO WALL on the other side, uppers dimensioned 4 x 20 5/8 EQ above the elevation | FAIL: exactly the 2 FE places marked by the reviewer |
| `treatment_without_fe.png` | base left end beside the wall finish / door, base right end against COLUMN BY OTHERS, tall unit between column and wall | FAIL: only the base left end (1); none at the column |
| `lounge_without_FE.png` | cropped sheet with no view title, architect note "PER DETAIL", sloped-ceiling lines above a tall unit, tall unit made of two stacked boxes, PL-B leg panel under a solid-surface top with OPEN TO WALL | FAIL: exactly the 5 FE places marked by the reviewer |
| `test_without_FE.png` | high-res scan, every FE removed | FAIL: fridge-side ends, microwave cabinet right end |

## How it works

| Step | Module | Method |
|---|---|---|
| 1. Views | `views.py` | OCR titles (`ELEVATION / PLAN / SECTION / DETAIL`); the line art above each title becomes that view's region |
| 2a. Linework | `geometry.py` | **Black** solid and dashed lines plus long **solid grey** lines are boundaries. Ignored: blue blocking lines, grey *dashed* "by others" outlines (fridge, TV), section-cut lines (thin lines ending at a section bubble). |
| 2a. Floor & scale | `geometry.py` | Floor = lowest long line (not a dimension line) on which wall and cabinet lines end. Scale = each dimension number paired with its two extension lines; the median of those that agree is used. |
| 2b. Cells | `geometry.py`, `classify.py` | Closed regions between lines are classified by evidence. **CABINET**: door/drawer swing lines, `ADJ`, `PL-x` tags, or part of a cabinet column. **OPEN**: `WALL FINISH`, `BACKSPLASH`, `TV`, or a large unmarked area. **EQUIPMENT_REMOVABLE**: `REF-x`, fridge, freezer, cart. **EQUIPMENT_PERMANENT**: `DW-x`, `MW-x`, range, `FIXED`. **WALL**: narrow, full height, no cabinet marks. **PANEL**: ≤ 4" wide and full height, including 1" end panels found as close parallel lines. **TRIM**: countertop edges, toe kicks, double lines. **OUTSIDE**: beyond the drawing. Equipment with cabinet above and below (e.g. a built-in microwave) counts as part of that cabinet. |
| 2c. Cabinets | `cabinets.py` | see "How cabinets are found" below |
| 3. Exposure | `sides.py` | Every cabinet edge is walked row by row to see what is across it. Stacked boxes along an edge are grouped into **BASE / MID / UPPER** zones by height, so each zone of a tall column needs its own FE. |
| 4. Expected FE | `sides.py` | rules FE-01 … FE-11 (table below) |
| 5. Actual FE | `fe_detect.py` | OCR `FE`, `F.E.`, `FIN END`, `FE (L/R)` → nearest side whose height range covers the tag, within 8" of the edge. Ties go to the exposed side and to the tag sitting outside the cabinet. |
| 6. Compare | `fe_detect.py` | FE needed: tag = PASS, no tag = **FAIL (FE NEEDED)**. Not needed: no tag = PASS, tag = INFO. Unidentified neighbour: tag = PASS, no tag = REVIEW. |
| 7. Output | `pipeline.py`, `run_qc.py` | JSON plus the annotated image |

### Rules (applied to the left and right end of every cabinet)

| What is beside the cabinet end | FE | Rule IDs reported |
|---|---|---|
| **Open space** | **needed** | FE-01 (left) / FE-02 (right); FE-03 when both ends are open |
| **Equipment** (removable: `REF-x`, fridge, freezer... or fixed: `MW-x`, `DW-x`, range; equipment tags / numbers `EQ-1`, `EQS0110`, `BIN0173`, `11-31x`). `FIXED` alone = a fixed shelf, not equipment | **needed** | FE-07 / FE-08 |
| **Wall** | not needed | FE-05 |
| **Another cabinet**, finished panel, or the run continuing in another view | not needed | FE-06; FE-04 when both ends are covered |
| Side of a full-depth unit (its end panel stands on the floor) above that panel, beside shallower wall cabinets | **needed** | FE-11 |
| Partly open / partly covered | needed if ≥ `EXPOSED_MIN_IN` (4") is open or equipment | adds FE-09 |
| Not identifiable | VERIFY | FE-09 |

**Knee space / open below.** A space labelled `OPEN TO WALL`, `OPEN BELOW`, `KNEE SPACE` (e.g.
under a sink) is open space. A panel drawn above it with only a finish tag (no door / drawer swing)
is the back wall seen through the opening, so it is open too. The cabinet ends on both sides of the
opening are therefore exposed: FE needed.

**Callout bubble lines.** Lines that start inside a section / detail bubble (found as circles and
from their sheet reference text, e.g. `MW8.3`, or `MW14` with the bubble letter above it) show where another view is cut. They are removed before
cabinets are found, so they are never taken as a cabinet end and never get an FE mark. A cabinet edge
that only starts close to a bubble (e.g. at the countertop right under it) is kept.

**Is it a cabinet? (checked first)**
- One tall cabinet whose door area is crossed only by shelf marks (dashed `= = =`) or a single line is
  ONE cabinet: one FE per exposed end. Stacked boxes are separate cabinets only when a double line
  (bottom of one box + top of the next) or a countertop separates them (upper / microwave cabinet / base).
- Hoods, appliances and tile / backsplash walls are not cabinets. Text like `11-31A BY OTHERS`
  (spec section 11 = equipment) marks equipment; `TILE` marks open wall.
- Grey dashed outlines (appliances by others) never split a cabinet end from what is beside it.
- Leader lines from tag boxes (PL-8, BD-2 ...) are not cabinet edges, even where they cross an appliance.
- Cells inside section / detail callout bubbles are ignored.

**Finished panels.** A free-standing finished panel (e.g. the 1" panel beside a refrigerator, standing
under the cabinet above it) is millwork too: each face that sees open space or equipment needs FE
(reported as `PNL-xx`). A grey double line is a panel by others (e.g. solid-surface waterfall): it
covers the cabinet end beside it, no FE.

**Open space under a cabinet.** When a space labelled `OPEN TO WALL` sits under a cabinet run between
the run's own end panels, the inner face of each end panel is seen through it: FE on each (reported as
`OPN-xx`, only at the run's outer ends).

**Small FE tags.** On low-resolution drawings OCR can miss tiny `FE` tags. The FE tags it did read are
used as templates to find the identical tags it skipped (same CAD font), so a present FE is not
reported missing.

**Bottom of upper cabinets.** Not checked (bottoms are not tagged FE). The check is still in the code:
set `CHECK_UPPER_BOTTOMS = True` in `fe_qc/config.py` to flag visible upper bottoms (rule FE-10).

An FE drawn on an end that doesn't need one is reported as `INFO` in the JSON and is not marked
on the drawing.

### How cabinets are found

1. Closed boxes in the black linework are classified (cabinet, open, equipment, wall, panel...).
2. Cabinet boxes are grouped by height zone (BASE / MID / UPPER). Boxes touching side by side, or
   stacked in the same column (e.g. a microwave opening over its drawer), are joined.
3. Each group is cut into separate cabinets at the joints given by the **dimension chain under the
   elevation** (e.g. `40 CLR | 28 | 18 | 36 | 18`). A cut is made only where the drawing also has a cabinet
   line there. Door-meeting lines and shelf lines inside a cabinet are therefore never treated as
   cabinet ends, and only each cabinet's outer left/right ends are checked.
4. Stacked boxes are two separate cabinets (each needs its own FE) when a double line or countertop
   band separates them, or when the joint line also cuts the finished end panel beside them. A shelf
   line stops inside the box.
5. Parallel diagonal lines all sloping one way in a box at the ceiling are sloped-ceiling / soffit
   lines, not door swings. That box is not a cabinet.
6. A lone finished leg panel at counter height that carries a countertop (a grey "by others" top is
   allowed) is checked on both faces, e.g. a PL-B panel with OPEN TO WALL beside it.
7. A note that only refers to a view ("COUNTERTOP PER DETAIL 13/A10.12", "SEE SECTION 3/A5.1") is not
   a view title. A cropped sheet with no view title is checked as an elevation.
8. Lines from section bubbles are removed before boxes are built, also when the bubble is cut off by
   the sheet edge (the line starts at the sheet's top edge; the elevation's own outer edge is kept
   because the ceiling and cabinet-top lines end at it).
9. Cabinet status never spreads across a long thin strip (48"+, a ceiling band or countertop).
10. Hardware tags with a hyphen (H-7.1, HW-7.1) are not sheet references, so they do not hide the
    PL-B tag next to them.
11. Open space beside a cabinet end that holds an equipment label (11-31A BY OTHERS, REF, DW) within
    36" is that equipment, even when its outline is not closed.
12. The floor line keeps its place when a single vertical-dimension number (e.g. a 4" toe kick) sits
    next to it, as long as 3 or more cabinet / wall lines end on it.
13. A horizontal **VIF** dimension runs wall face to wall face (its line is read from the drawing and
    must match its number). Boxes wholly beyond it - the wall section, the vertical dimension
    strings at the side - are wall / annotation, never open space beside a cabinet. Millwork drawn
    beyond that wall (a second unit in the same view) is not bounded by it: only what lies past the
    outermost such unit is wall.
14. **Panels.** A panel is found as two parallel black verticals 1/2"-4" apart, at least 24" long,
    standing on the floor (grey double lines are panels by others). It is our millwork when a
    cabinet sits on it, it carries a countertop, or it is the end panel of a cabinet beside it that
    runs on more than 12" past that box (a leg down to the floor). Along that leg, each face that
    sees open space or equipment for at least 12" needs FE - the outer face and the inner face seen
    through the opening (OPEN TO WALL) under the cabinet.
15. A unit whose own end panel stands on the floor is full depth. Above where that panel stops, its
    side beside shallower wall-hung cabinets stands proud and needs FE (FE-11).
16. Wall cabinets take their joints from the dimension chain ABOVE the elevation (e.g. 4 x 20 5/8 EQ);
    base and tall cabinets from the chain under the floor.
17. Building structure written beside a cabinet end (COLUMN, CHASE, PILASTER, FURRED WALL) covers
    the end like a wall: no FE. It is not equipment.
18. Sheet references in callout bubbles (MW6.4, A7.207) never name equipment, even when they start
    with an equipment code (MW = microwave). A vertical line that crosses the floor line is a panel /
    cabinet edge, never a tag leader, even if its extension end touches a dimension number.

All thresholds, keyword lists and client-standard choices are in `fe_qc/config.py`.

## Output (per side check)

```json
{
  "side_id": "S10", "cabinet_face": "left", "tier": "MID",
  "edge_from_left_in": 66.7, "height_range_aff_in": [33.4, 62.3],
  "neighbor": "EQUIPMENT_REMOVABLE", "exposure": "EXPOSED",
  "exposure_by_neighbor_in": {"EQUIPMENT_REMOVABLE": 26.9},
  "rule_ids": ["FE-07"], "expected_fe": "REQUIRED",
  "actual_fe": true, "fe_evidence": [{"text": "FE", "conf": 0.999, "bbox": [501, 275, 517, 288]}],
  "status": "PASS", "message": "FE required and indicated.",
  "notes": ["Next to equipment: FE FE FE REF-1 BY OTHERS."]
}
```

The JSON also lists the cabinets (FE-03/04), every classified cell with the reason for its type,
the scale and how it was found, the section lines ignored, any unmatched FE tags, and the raw OCR text.

## Limitations

- It is tuned on the sample drawings above (from 882 px screenshots to high-res scans). New styles (line weights, tag wording, scan
  noise) may need `config.py` adjustments. Check the annotated image whenever a result looks wrong.
- Elevations show no depth. A cabinet next to a shallower cabinet counts as covered (no FE), as your
  rule says. If depth differences matter, they need the plan view, which is the next step.
- Equipment is recognised from its label text. Unlabelled objects become UNKNOWN → REVIEW.
- Heavily skewed or noisy scans should be deskewed or cleaned first. OCR expects reasonably sharp text
  (small images are upscaled 3× automatically).

## Latest update
See README_V24.md for wall-side candidates and continuous end runs.

## V2.5
See README_V25.md for equipment enclosure and floating wall candidate validation.

## V2.6
See README_V26.md for changes, sample tests and limitations.

## V2.7
See README_V27.md for microwave housing and continuation validation.

## V2.8
See README_V28.md for changes and validation.

See README_V29.md for the latest targeted correction.

## V3.0
See README_V30.md for the experimental full-page workflow and known limitations.

## Latest version: V3.2.2
See README_V322.md for toe kick corrections, test results and limitations.

## V3.2.3
See README_V323.md for toe kick updates and limitations.
