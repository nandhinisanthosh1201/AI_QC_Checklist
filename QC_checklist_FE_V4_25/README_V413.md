# FE V4.13 - Hardware-aware door classification

Based on V4.12. Before cabinet grouping, match native hardware schedule descriptions (double-acting spring hinge, floor spring, door closer, panic hardware, gate latch) to local hardware callouts by a bounded connected vector leader. Require a unique swing-face candidate; preserve shelf/drawer evidence. The gate is classified DOOR, not a cabinet. Tag numbers and sheet coordinates are not hardcoded. Existing raster heuristics are unchanged.

Validation without OCR at default 200 DPI:
- Test74 clean native drawing: H-1.8 linked to McKinney double acting spring hinge; cell 26 excluded as DOOR; zero cabinet groups and zero FE flags. Overall REVIEW due to unrelated candidates, fallback view crop, and no detected cabinets. The reception panels are not fully validated.
- Test68 FE-removed native drawing: 5 groups, 10 sides, 8 PASS, 2 expected FAIL at the left side of ADA sink casework and adjacent base run.
- 42 unit tests passed (37 previous and 5 new). See REGRESSION_V413.txt.

Limitations: native text and connected vector leaders required for this new rule; ambiguous or fragmented associations are not resolved. Schedule matching is a local row heuristic, not a full hardware-table parser. Full project regression and broad door/panel classification are not complete.

Run: python run_qc.py drawing.pdf --out output --no-ocr --no-ocr-dump
Tests: python -m unittest test_v44 test_v46 test_v47 test_v48 test_v49 test_v410 test_v411 test_v413 -v
