DRAWING VS SCHEDULING V3_13 - release notes
Baseline: V3_12, preserved as phase3_validation_v312.py; V3_11 guard remains within the baseline.

Changes approved by user:
1. S/D-numbered section/detail drawing sheets without material or hardware rows do not require local schedules. Generic compact schedule warnings and empty local hints do not block validation on these sheets. Actual extracted schedules and specific errors are preserved. Tags still require applicable parent elevation schedules. No hardcoded project or page numbers.
2. Only native graphical callout references are used for grouping. Textual continuation notes and other unboxed textual references are retained in diagnostic records but excluded from validation. Exact missing target IDs are not guessed or corrected. Native text with no detected graphic does not establish a relationship.
3. Every drawing sheet has its own primary group (sheet_groups). For exact targets with missing source ownership, use nearest compatible view caption, prioritizing a nearby caption band; locator plans are excluded. If an orphan plan shares a sheet whose established parent roots all use the same physical schedule sheet, apply that secondary parent scope. Do not merge distinct parent schedule sheets or unrelated standard S/D details. Existing cross-sheet module group metadata is retained.
4. Preserve the V3_12 negative decision safeguard: a newly inferred absence remains REVIEW_REQUIRED until a real audit confirms completeness, scope and relationships. Removing a spurious warning does not prove the absence of a tag.

Run: python -m pip install -r requirements.txt
     python main.py "original_submittal.pdf" --out-dir Output/V3_13
Replay with matching PDF: python replay_v313.py "result.json" --pdf "matching.pdf" --out-dir Output/replay
The replay creates result.json and qc_validation.json. Use main.py with original PDF to generate fresh annotated output.

Verification: 11 test scripts passed, including test_v313.py. Three saved extraction replays completed using matching annotated PDFs for native reference evidence. See V3_13_regression_summary.json. No full new original-PDF runs or Railway deployment have been verified.

Important outcomes: Midway 30 optional schedule sheets (27 generic warnings); 258 physical findings remain guarded new absence reviews. Market 17 unresolved references reduce to one (D2/8.19); 6 source recoveries, 10 previously unresolved continuation references excluded. Additional text notes excluded under bubble-only rule. Stanyan retains six genuine unresolved target references and one previous PASS becomes REVIEW_REQUIRED (WV-A, sheet MW8.5, text-only D/MW8.5 link removed). This is an explicit conservative consequence of the new policy.

Limitations: caption distance is not full drawing viewport segmentation; raster/fragmented callout graphics may be missed. Strict bubble-only grouping can omit legitimate written references. All exclusions and relationship changes are auditable. Classification counts are not accuracy measurements. No project-specific exception for Stanyan was added.

--- HISTORICAL README ---
DRAWING VS SCHEDULING V3.4 - Dynamic schedule-derived tag shape matching
Requires Python with pymupdf, numpy, opencv-python, Pillow. Existing Phase 1B.3 GPU environment can be reused; main.py uses native extraction only.
Run: python main.py "C:\Path\Submittal.pdf" --out-dir Output/phase3
Or supply a folder of PDFs. --no-markup skips annotated PDF.
Output per PDF: result.json (extraction), qc_validation.json (decisions), qc_annotated.pdf (permanent markup).
PASS no markup; FAIL unused red, unscheduled orange; REVIEW_REQUIRED yellow. Missing exact boxes are reported as UNLOCATED. The two categories are MATERIALS and HARDWARE; finish maps to MATERIALS.
Common-only mode compares against common schedules. Group mode uses only the elevation-to-section/detail callout graph for validation scope, including nested references across primary groups. Primary consecutive groups remain diagnostic metadata only. Unlinked plans/sections/details require review; no primary-group fallback. Local alternate schedules must be on graph-linked pages. Schedule usage is checked against linked view IDs, not every view on those pages. Unresolved relevant callouts prevent confirmed negative findings. Common entries are master reference only in group mode; local rows are checked for usage. Related-sheet or master-only matches cannot override a missing parent schedule.
Compact local table fallback is based on uploaded V2.5, not independently proven complete. Rows are retained with LEGACY_COMPACT provenance. Unknown multiword codes must match a known label; unknown hyphen/dot/underscore patterns remain candidates. This removes tested boxed notes but can miss unknown space-separated codes. Native closed polygons only; fragmented or raster tags may be missed.
V3.2: Local schedule unused tags fail without manual audit when no matching or possible usage exists in related views and no detected uncertainty exists. A recovered compact schedule advisory alone does not block FAIL. Actual warnings, unresolved references, missing parent views, uncertain scope and missing schedule tag locations still trigger review. Common schedule and drawing-to-schedule decisions retain the prior audit policy. Automated absence is not a guarantee of extraction completeness. Do not use an audit unless a reviewer actually verified routing, sheet completeness, scope, extraction and relationships. Copy audit_example.json and enter actual verified PDF page numbers (1-based). Use --audit path.json for one PDF only. Audit is an external human assertion, not automatic accuracy verification. Graph ownership and sheet identification remain heuristic. No GPU/OCR fallback is executed by main.py. No production accuracy claim.
Test: python test_validation.py. Synthetic validation tests were run for this update. No project PDFs were supplied for end-to-end retesting. Existing extraction, callout detection heuristics and common schedule policy are retained.

V3.3 changes (2026-11-30)
- Recover title numbers from nearby separate identifier text; resolve exact sheet/view references.
- Run compact schedule fallback even if native extraction finds a partial table; merge nonduplicate rows and exclude the full compact table region.
- Recognize six-sided chamfered material tags in addition to octagonal and rectangular tags.
- Include plan sections and reverse plan-to-elevation links in secondary groups. Ignore external architectural reference patterns when no internal target exists.
- Local usage is based on exact code/category in connected views, independent of drawing-level PASS. Section-sheet schedules use linked elevation roots. Unrelated plumbing/equipment/accessory warnings do not block material/hardware unused decisions.
- Common schedule and negative drawing-to-schedule audit policies retained.
- Regression tests passed. Tested extraction and validation (no markup) on pages 10-14 from the supplied previously annotated Sutter PDF: 145 PASS, 14 REVIEW, 5 FAIL (all H-1.2). MW1.1 alone: 35 PASS, 1 FAIL (H-1.2). Full 80-page original input and fresh markup not yet tested. Title and compact-table heuristics require further project testing.
- Run on original unmarked PDF to avoid retaining existing yellow markups.

V3.4 - Dynamic schedule-derived shape references
- Two-pass extraction learns compact closed contours from material/finish/hardware schedule labels, excluding full table borders, neighboring ruled cells, other text and known previous QC rectangle styles.
- Stores per-label/category references and normalized contours in result.json (schedule_shape_library and per-page schedule_shape_references). Drawing candidates record shape_match and shape_score. Geometry matching uses vertex count, normalized contour moments, aspect ratio and fill ratio; supports closed polygons and sampled Bezier contours with bounded tolerances. Exact code templates take priority, with category templates for new tags. Legacy shape fallback is retained when no applicable template is available.
- Known text with an unconfirmed enclosure, mismatched shapes, or ambiguous categories is REVIEW_REQUIRED, not confirmed usage. Potential usage prevents a definite unused failure when in applicable views. Secondary grouping and audit policy otherwise unchanged.
- Test: python test_dynamic_shapes.py and python test_validation.py. Both passed, as did Python compilation.
- Actual annotated-PDF subset test: original pages 4, 15-17 (common schedule and MW3.1-MW3.3); 54 learned references, 57 learned drawing matches, 69 PASS, 7 REVIEW, 1 FAIL. QZ-B: six-sided reference, nine detected drawing occurrences, both local schedule entries PASS; three drawing-level reviews on MW3.2 remain due to grouping/applicability. Original pages 10-14: 145 PASS, 15 REVIEW, 5 FAIL (all H-1.2); one additional unverified enclosure review. Full 80-page annotated PDF run exceeded execution time and did not complete. Original unannotated PDF and fresh markup not verified.
- Limitations: native vector paths and extractable text only; arbitrary fragmented paths and raster-only shapes are not reliably reconstructed. Rule-based shape similarity and table-cell exclusion are heuristic; test across project templates. Use original unmarked PDF for production runs.

V3.5 - Physical view titles, ownership and local decision correction
- Supersedes V3.4 ownership and local negative-decision policy. Physical title detection uses independent title/scale lines and nearby drawing numbers; identical titles at different positions are retained. Legacy titles remain a fallback. Ownership uses horizontal title boundaries and increased vertical weighting; ambiguous ownership remains reviewable.
- Key-plan locator references are excluded from the elevation/section validation graph. Exact sheet/view references and secondary grouping remain mandatory; primary groups are not a fallback.
- Multiple parent schedules can PASS when all contain the same category/code and scope is not uncertain. Conflicting schedules still require review. An orphan tag on a related sheet with the matching local schedule prevents a definite unused failure but does not create a PASS by itself.
- Local unscheduled tags may FAIL without an audit when a learned shape matches, applicable parent schedules contain the category, no matching code exists in applicable/related/common schedules, and no detected relevant uncertainty exists. Legacy fallback shapes and common-schedule negative decisions retain their earlier conservative audit policy. Missing bbox is a markup issue. Category-specific warnings are filtered. Review reasons are recorded in review_reason_codes.
- Full 80-page replay of supplied V3.4 extraction and annotated PDF: 1676 PASS, 104 REVIEW, 55 FAIL (all unused). Original V3.4: 1522 PASS, 259 REVIEW, 54 FAIL. Views 322 -> 333; groups 65 -> 66; unresolved reference list 86 -> 5 (includes removal of key-plan locators, not all resolved). H-8.0 on MW7.1/MW7.2 now passes; QZ-B 40 PASS/4 REVIEW across both directions. H-1.2 40 FAIL/4 REVIEW. New unused findings require manual spot-check, notably H-X.X and H-2.1. No actual unscheduled tag was observed in the supplied data; synthetic test verifies automated path.
- Replay is not a fresh full PDF extraction or markup test. It recalculates physical titles and ownership using the annotated PDF plus existing V3.4 schedule/tag/callout extraction. Run main.py on the original unmarked PDF for fresh output. Heuristic ownership and shape extraction still require multi-project and manual ground-truth validation.
- Tests: python test_validation.py; python test_dynamic_shapes.py; python test_v35.py. All passed; Python compilation passed.
- Optional replay: python replay_validation.py "qc_annotated.pdf" "result.json" --out-dir Output/replay (PDF must be the same document/page order as saved result; replay does not generate markup).

V3.6 changes and validation notes
- Keep native schedule-derived contours, with a second, independently normalized X/Y contour comparison for convex shapes with equal vertex counts. Original comparison remains guarded. Normalized vertex tolerance 0.18 is heuristic, not universal.
- Deduplicate coincident PDF words; exclude pages without drawing classification from drawing candidate validation. Recognize numeric, MW numeric and S/D sheet references in compact callouts. Exclude overall floor-plan locator references.
- Shared PLAN/PLAN_SECTION views with a local schedule and same numeric sheet-family parent with overlapping schedule codes prefer that family; the graph is retained. This is a heuristic for known sheet numbering conventions, not an authoritative module scope determination. Shared sections/details retain existing parent conflict safeguards.
- Collective schedule-to-drawing usage across applicable secondary groups retained; no requirement for every group to contain every scheduled code. Common-only negative checks retain audit safeguards. Unresolved references, uncertain shapes and incomplete schedules remain REVIEW.
- Optional replay: python replay_shapes.py result.json --out-dir Output/replay (or --pdf original.pdf for fresh drawing candidate/reference extraction with saved schedule index; ensure exact matching PDF).
- Test commands: python test_validation.py; python test_dynamic_shapes.py; python test_v35.py; python test_v36.py.
- DGS saved polygon replay: 607 PASS / 347 REVIEW / 25 FAIL, versus 6 / 953 / 25. Selected 12-page re-extraction plus saved polygon replay: 640 PASS / 335 REVIEW / 25 FAIL. Pages 71-73 each recovered six previously missing schedule rows. Pages 7-10: 49 PASS, no review/fail. H-1.9 detected on pages 15/16/18, remains REVIEW due to other uncertainties. Sutter saved polygon replay: 1682 PASS / 98 REVIEW / 55 FAIL. These are not measured accuracy or fresh full original PDF runs. No fresh annotated output verified. Original unmarked PDF full execution and manual verification required.

V3.7 - Parent-specific schedule validation
- Each elevation retains its own parent schedule. Shared child views create independent findings for each resolved parent, with parent_elevation_ids and applicable_pages. A match against another parent or common schedule is REVIEW, not PASS for the missing parent. All resolved links retained; the V3.6 numeric-family exclusion is removed. Direct elevation-to-plan links also supported. Key-plan locator titles recovered where legacy parser returned KEY + PLAN.
- Explicit schedule_applicability, parent_schedule_pages and schedule_copy_pages in qc_validation.json. Same-sheet parents share a schedule. Connected child copies map only when exact category/code/description/scope sets match (standalone hardware quantity X normalized). Independent schedules are not merged solely because they share a standard section or detail. Identical repeated schedules can pool when shared local plan/plan-section evidence exists; this is a heuristic, not definitive semantic scope proof. Differing copies or missing parent schedules remain REVIEW. Confirmed usage requires PASS in the governing parent context.
- Compact adapter rows are separated using preceding schedule headings inside the extracted table band. Non-material/hardware categories are excluded from current QC; page-local excluded codes without a genuine material/hardware definition are excluded from drawing candidates. This is a geometry heuristic, not universal table recognition. Original review annotations may still interfere; run clean original PDFs.
- Existing conservative uncertainty handling remains; tag-specific callout relevance, secondary search, general title-block/index recovery, and SIM applicability reasoning are NOT fully implemented in this update. Common-only audit policy and dynamic contour matching retained. Findings may increase because shared tag occurrences now have one result per parent. Markup deduplicates equal status/kind/position; inspect JSON for all parent contexts.
- Tests: python test_validation.py; python test_dynamic_shapes.py; python test_v35.py; python test_v36.py; python test_v37.py. Earlier tests updated for intentional parent-specific behavior. Python compilation passed. Full Pacific 43-page marked-input extraction and validation tested with --no-markup; final quantity-placeholder normalization replayed against that extraction. Fresh annotated PDF not generated or visually verified. DGS and Sutter saved-data replays are not fresh extraction tests. No measured QC accuracy claimed.

V3.8 - parent-specific relationship recovery and evidence refinement
================================================================
Retains V3.7 parent-specific validation and shared-schedule rules.
- A missing source owner can be recovered when the sheet has exactly one
  non-locator plan/plan-section, a uniquely resolved elevation target and a
  callout within the vertical drawing/caption range. Ambiguous multi-view
  ownership and missing target IDs remain unresolved. Recovery is logged.
- Floor-plan and key-plan locator references are excluded from QC graph edges.
- For a differing child schedule with exactly one connected parent, individual
  rows matching the parent's code/category/description/scope evidence can be
  validated using that parent's group. Other rows remain REVIEW. The full
  child schedule is NOT merged into the parent schedule.
- Editable PDF annotations are removed from the in-memory extraction copy.
  Original source is never overwritten; markup is drawn on the original PDF.
  Flattened annotations are not reliably distinguishable, and annotations
  intentionally used for production drawing tags require special handling.
- Secondary exact text search for split scheduled codes retains uncertain
  evidence as SHAPE_UNVERIFIED, never as confirmed graphical usage.
- Compact schedule warning is suppressed on section/detail-only sheets only
  when no tables, no hints and explicit absence of schedule headings are found.
- Markup labels show parent context (or parent count when more than two);
  JSON retains individual parent findings and deduplicated markup records.

Fresh Pacific Workplaces (43 pages, source with editable reviewer comments):
V3.7: 533 PASS, 72 REVIEW, 0 FAIL. V3.8: 545 PASS, 48 REVIEW, 1 FAIL.
16 -> 7 unresolved references; 14 secondary groups retained.
Page 11 now joins page 14; H-4.1 child schedule discrepancy remains REVIEW.
Page 29 H-4.1 is UNSCHEDULED against H-4.1.2 in its parent schedule.
Remaining review findings are not a measured accuracy score. Remaining
unresolved multi-view ownership and missing target IDs are not guessed.
General tag-specific coverage verification, SIM applicability and stronger
sheet-ID/index reconciliation remain future work. Secondary text evidence
is not a full independent raster or shape verification pass.

Run: python main.py "path/to/submittal.pdf" --out-dir "Output/V3_8"
Run regression scripts: python test_v38.py (and the prior test*.py scripts).

V3.8 hotfix: non-mutating schedule lookups prevent dictionary-size iteration errors on sheets without schedules. Run test_v38_hotfix.py for regression.

V3.9 - generalized extraction candidate (2026-12-02)
- Independent native header/grid recovery of material, finish and hardware rows; legacy extraction retained. Title-block field recovery in native/display coordinate frames; descriptive note exclusion with native text evidence. Parent-specific validation retained.
- Run: python main.py "path/to/submittal.pdf" --out-dir "Output/V3_9"
- All seven existing test scripts passed. Five full PDF runs completed (Pacific source PDF with reviewer comments; other four QC-overlay-stripped test copies, not original source PDFs).
- Results (PASS / REVIEW / FAIL): Pacific 545 / 29 / 1; Sutter 2008 / 86 / 54; CCC 530 / 54 / 6; UC Davis 517 / 56 / 0; Chula Vista 1479 / 5 / 49.
- Classification counts are not accuracy measurements. New or changed failures and excluded note candidates require manual ground-truth checks. Shared-view tag applicability, unnumbered detail ownership, ambiguous table termination and complete absence verification remain limitations. Native vector/text heuristics are not universal. No production-ready claim.

V3_14: see V3_14_CHANGES.txt for new independent bubble QC and limitations.

V3_15: terminal-only bubble report; see V3_15_CHANGES.txt for current output behavior (supersedes V3_14 bubble file instructions).

V3.16 strict callout policy: see V3_16_CHANGES.txt
V3.17: source-context callout routing. Overall/floor/locator plan -> key plan; key plan -> detailed plan; detailed plan and plan section -> elevation. Exact printed target remains mandatory. Locator references do not require room-title matching because locator captions are generic. Elevation callouts retain V3.16 group matching. Section direction and schedule validation unchanged. Terminal only; expected and actual target roles displayed. No project-specific exceptions. Missing indexed targets fail, which can reflect incomplete input or extraction rather than drafting errors. No exhaustive marker coverage or spatial correspondence claim.
Replay: MBCC 255 PASS / 47 FAIL (previous 182 / 120). UC Davis saved graphical extraction 37 PASS / 13 FAIL including locator references; three previously identified detailed-plan errors retained. No fresh PDF extraction or visual verification of remaining failures in this release.

V3.18 supersedes prior callout policy. Replay: python replay_bubbles.py result.json --pdf original.pdf
See V3_18_CHANGES.txt.

V3.19 development update: see V3_19_CHANGES.txt for limitations and replay results.

V3.20: see V3_20_CHANGES.txt for geometry update and limitations.

V3_21: See V3_21_CHANGES.txt for current two-bubble policy and verification.
