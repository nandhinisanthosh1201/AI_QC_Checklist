# Plumbing & Equipment Schedule QC Engine (generalized, v2)

```
python qc_engine.py --submittal SUB1.pdf [SUB2.pdf ...] \
                    [--plumbing PLUMBING.pdf ...] [--arch ARCH.pdf ...] [--set PERMIT_SET.pdf ...] \
                    --out qc_out
```
Outputs `qc_out/QC_Report.xlsx` + `qc_out/QC_Report.json`. Nothing project-specific is hard-coded.
Optional: `export OPENROUTER_API_KEY=...` → Qwen semantic make/model verification (else local rule-based).
Requires: PyMuPDF, pdfplumber, openpyxl; `tesseract` on PATH for the OCR route.

## Validated on
| Project | Inputs | What it exercised |
|---|---|---|
| DGS SREOC Costa Mesa | 1 submittal, separate Plumbing (29 p) + Arch (130 p) sets | TAG headers, `WC-1` tags, nested P501 fixture schedule, stacked tables |
| WBD Santa Clara | 3 submittals (MOD 11 re-issued Rev B), one combined permit set (64 p) | `MARK` / `CODE/ARCH NO` headers, `A1` tags, alias cells `IM-1 / B1`, rotated sheet with outlined text (OCR), no-grid tables |

## Pipeline
| Step | What | Module |
|---|---|---|
| 1 Scan | words in display coords (rotated sheets), sheet no. from title block (P501, AE620, AN-5.0, 8P1.1, 4.5), discipline from sheet prefix (P/M/E/F → else ARCH), MOD, submittal date | `qc_engine.py` |
| 2 Supersede | same MOD in several submittal files → latest submittal date wins; older pages indexed as SUPERSEDED | `qc_engine.py` |
| 3 Discover | nested fixture schedule (TAG+FIXTURE+MANUFACTURER) | `plumbing16_extractor.py` |
|  | titled "... SCHEDULE" whose header has TAG/MARK/CODE + MAKE/MODEL/MFR/DESCRIPTION → cropped table | `task3_extractor.py` |
|  | in-scope titled schedule with no text layer → tesseract (psm 11) + vector grid row snapping | `qc_engine.py` + `task3_extractor.py` |
|  | submittal "BY OTHERS" plumbing / equipment / appliance / accessory tables | `plumbing.py` |
| 4 Index | every occurrence of every submittal tag in every set; hyphen-less tags need supporting words (BY OTHERS / item name) so section bubbles "S1" or details "D1" are not miscounted | `qc_engine.py` |
| 5 Verify | each submittal row vs every master defining the tag (+ aliases, + items referencing it): make, model (boundary-safe), finish (typo-tolerant), TBD/missing | `qc_engine.py`, `qc_cross_check.py` helpers |
| 6 Checks | cross-page inconsistency, callout not scheduled in its MOD, near-miss model labels, mounting conflicts, arch↔plumbing size/mount/accessibility, dangling refs, undefined tags with candidate equivalents | `qc_engine.py` |

## Excel sheets
Summary · **Tag_Source_Matrix** (tag, alias tags, QC status, defined in Plumbing/Arch sheets, referenced by, verified against, submittal schedule & callout sheets, MODs, files, plumbing/arch drawing sheets) · **Findings** (severity, check, detail, where = sheet [file page], MODs) · Cross_Check (field-level) · Tag_Index (every occurrence + role + context) · Submittal_Extract · Masters.

## Tuning (top of qc_engine.py)
`TAG_RE` / `TAG_FIND_RE` (tag format) · `SCOPE_RE` (which schedules are masters) · `HDR_TAG`, `HDR_DESIGN` (header words) · `SHEET_RE` (sheet-number format) · `TBD_VALUES`.

## Fixes made to the project modules
- `plumbing.py`: **bug fix** – cells were assigned by word x0 with an overlapping ±5 px tolerance, so words starting just right of a grid line fell into the previous column (WBD: model "STAINLESS"); now by word centre. Stacked tables stop at the next title; title regex covers FIXTURE / APPLIANCE / ACCESSORY schedules.
- `plumbing16_extractor.py`: row borders = lines spanning TAG and last column (was fixed `>2500px`); sub-components sliced by drawn divider lines; header bottom snapped to border; robust MODEL parsing; `--page`.
- `task3_extractor.py`: `process_page()` runs on any page-like object (crop, rotated sheet, OCR); MARK/CODE/first-column tags; hyphen-less tags; header merge gap scales with font; grid line used only if it separates neighbouring headers (else header midpoints); wrap lines above a tag fold in only if directly above (≤10 px); non-tag rows (e.g. `AED`) don't leak into the next tag.
- `qc_cross_check.py`: local verifier when no API key; boundary-safe model match (EAF-200 ≠ EAF-2000); still runnable standalone.

## Known limits
- OCR can misread a letter inside a code (8P1.1 `WD-1` read as `WO-1`); the arch alias (E1) is still matched. OCR-sourced definitions are tagged `(OCR)`.
- Hyphen-less tags drawn alone in a symbol (no nearby words) are not counted as drawing callouts, by design.

## v3 changes (555 Market Center)
- **TYPE / ITEM NO. / CODE/ARCH NO headers** are recognised as tag columns, and two-line headers are merged ("ITEM"+"NO.", "CODE/ARCH"+"NO") (task3 FIX 12; the qualifier merge has a wider gap).
- **Letter-suffix tags** are supported: P8A, TA-9B, KS-2A.
- **Row bands**: wrap lines fold into a tag only within the same ruled row (FIX 9/11). This fixes the P0.02 LV-1 row mixing.
- **Gutter detection** handles schedules with no vertical grid lines (FIX 10).
- **Dual and alias tags** ("LV-1/P5", "IM-1 / B1", "KS-1 & KS-2") are indexed under every token. If the arch and plumbing sources disagree, the engine raises a *dual-tag* finding, including the case where the submittal matches NEITHER source.
- **Cross-link columns** ("TAG ON FS DRAWINGS") show up as *Linked items* in the Tag_Source_Matrix.
- **"SEE FS / SPEC / ARCH DRAWINGS"** is reported as DEFERRED, not as a mismatch.
- **Model linkage across tag systems**: a submittal model that is scheduled under a different tag is reported as "Model scheduled under another tag".
- **TBD consolidation**: one finding per tag and item. It lists what the design documents specify.
- **Model-mismatch de-duplication**: models are compared after normalisation, so K36787-4-CP and K-36787-4-CP are treated as one model.

Regression status (v3): DGS findings are identical to v2. WBD is identical except that the S2 TBD is now consolidated. On 555 Market: 8 tags, 12 HIGH, 3 MEDIUM.

## v4 changes (CPH Health Education Hub)
- **Manufacturer cut sheets** (new module `cutsheet_check.py`, CLI `--cutsheet A.pdf B.pdf ...`). Spec pages and cut-out templates are matched to submittal rows by the tag in the file name (`Lav-1_...`) plus the make, or by the base model number. The engine checks:
  - make;
  - **model option codes segment by segment** (e.g. a missing `BDM`);
  - finish, with synonyms (`#01 Cotton` = COTTON WHITE);
  - series names that are not on the sheet.
- **Installation facts vs submittal drawings.** The engine reads these from the cut sheet:
  - cut-out template size;
  - faucet hole Ø;
  - minimum counter thickness for the supplied brackets;
  - ADA counter height;
  - ADA lavatory set-back from the front edge.

  It compares them with the stacked-fraction dimensions (`page_dims`) and the "x" THICK" material text on every submittal sheet that carries the tag. Results go to Cross_Check (note = installation) and to Findings.
- **No design set given**: the tag status is `NO DESIGN SOURCE [- CUT SHEET OK / MISMATCH]`. The engine does not raise HIGH "Not defined".
- **plumbing.py wrapped cells**: text lines are grouped into ruled row bands, so a model or comment split over 2 lines is joined (`SF-2350-BAT-CP-0.35GP` + `M-MLM-FCT`). The next stacked title is no longer read as a row. A trailing "TYPICAL" is stripped from the make.
- **Digit-less tags in a TAG column** (`SD`, `GB`) are accepted.

Regression (v4): DGS, WBD and 555 findings are identical to v3.

## v5 changes (Sutter 660 J St)
- **Text-mode submittals** (`text_submittal.py`): `--submittal X.pdf.txt` is accepted.
  - Pages are rebuilt from the title-block footers (`.dwg … ©` line).
  - The sheet number is the text in front of the company address that repeats on every footer. The MOD comes from `Mod NN` in the CAD path or the MOD # value.
  - Schedule rows are split into TAG / MAKE / MODEL / FINISH / COMMENTS by token rules, and wrapped comment lines are joined.
  - Stacked fractions are rebuilt (`213` / `8` → 21-3/8").
  - Equipment item numbers (18A, 53B) are accepted as tags.
- **ARF (Architect Response Form) parsing** works in both PDF and text mode. Plumbing-related bullets become findings: "Open ARF question", HIGH when the bullet mentions a conflict, ADA reach, or model number. They are linked to the tags named in the bullet, or to the tags of that MOD / section sheet that fit the bullet's keywords.
- **Cut-sheet model relation** (`relation()`):
  - EXACT;
  - VARIANT (the submittal adds a short suffix: LRAD-221955 vs LRAD2219);
  - OPTION (letters or segments inserted: LR3319 vs LRQ3319, SF-2350-BAT-CP… vs SF-2350-BAT-BDM-CP…);
  - OPTION+VARIANT.

  Models are taken from the sheet text, the family tables and the **file name** (`elkay-lrq3319-installation-sheet.pdf`).
- **Family/dimension table rows** (e.g. the Elkay LRAD/LRADQ table): the fractional sizes in the row are compared with the cut-out dimensions drawn on the submittal.
- **Cut sheets that no submittal row uses** are reported as possible missing items. An install guide with no model number is linked to the same make's spec sheet.
- The status column only says "CUT SHEET OK/MISMATCH" when a cut sheet actually relates to the tag.

Regression (v5): all earlier DGS / WBD / 555 findings are unchanged. New ARF findings were added to each project. CPH is unchanged apart from reworded cut-sheet findings and its ARF item.

## v6 - generalized release + regression suite
### One command per project
    python qc_engine.py --auto <every file you have for the project> --out qc_out
`classify_inputs.py` decides what each file is from its content (`--submittal/--plumbing/--arch/--set/--cutsheet` still work):

| Role | Rule |
|---|---|
| SUBMITTAL | 'MOD #' title block on most sampled pages, or a .txt extract with a submittal title block |
| PLUMBING / ARCH | drawing sheets found in the title block, at least 80 % of them in one discipline |
| SET | drawing sheets from several disciplines; the discipline is decided per sheet |
| CUTSHEET | short manufacturer document (spec, installation or template wording) with no drawing title block |
| DUPLICATE | a small drawing extract whose sheets are all in a bigger set that was also given. It is ignored, which avoids double masters |

### Regression suite
    python run_regression.py                    # run all projects in projects.json, check, compare with baseline/
    python run_regression.py --update-baseline  # accept current results
    python run_regression.py --reuse --only CPH_Health_Education_Hub
Checks per project:
- the engine runs;
- the input roles;
- the extraction volume;
- must_find (real issues that the engine must keep finding);
- must_not_find (false positives that must stay fixed);
- Tag_Source_Matrix fields;
- an exact diff of the findings against the baseline.

Output: `Regression_Report.xlsx`, with these sheets: Overview, Checks, Baseline_Diff, All_Findings, All_Tags, Inputs.

To add a project, add an entry to `projects.json`: its files, min_rows and min_tags, and a few must_find items. Then run `--update-baseline --only <name>`.

### v6 fixes
- The cut-sheet model comparison no longer recurses exponentially. CPH runtime fell from 160 s to 1 s.
- ARF bullets are kept only when they mention plumbing or equipment wording or a scheduled tag. Tags are linked by whole-word keyword match.
- The "series name not on sheet" check is limited to spec pages, not cut-out templates.
