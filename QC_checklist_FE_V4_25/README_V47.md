# V4.7 development release

Incremental integration into V4.6, not a complete replacement architecture. No project names, page numbers or FE tags are detection features in the new module.

- `fe_qc/general_v47.py`: conservative dimension-axis filtering (numeric label + ticks), simple cabinet recovery (enclosure + upright pull + component ID and finish/alignment), explicit non-casework scope guard, mixed cabinet/vanity adjacency using union of adjacent spans. Partial overlaps are REVIEW rather than suppressed. Existing wall, continuation, sink and tag association functions retained. Dimension extensions are not comprehensively removed. Native vector recovery only; raster OCR still required.
- `test_v47.py`: seven synthetic tests. Run `python -m unittest test_v44 test_v46 test_v47 -v` (15 tests passed in development environment).
- Actual PDF runs: 11 native test inputs; test51 improved from one failed side to zero, but page remains REVIEW; test52 still one failed side and unmatched tag; test53 two unmatched tags; test49 three failed sides not ground-truth validated; test50 N/A; test55-57 expected missing sides detected (R/R/L) and originals each two PASS sides with REVIEW warnings. These are not complete project accuracy metrics.
- Test54 and test58-66 supplied as annotated raster images; clean native originals not available in this workspace. RapidOCR unavailable here. Not end-to-end validated; do not assume all scenarios fixed. Reception/soffit recovery, full cross-sheet linking, complete dimension-extension removal, broader panel recovery, multiple vanity detection and raster parity remain pending. No complete 39-page regression in this release.
- Run `python run_qc.py "drawing.pdf" --out "output" --no-ocr-dump`.
