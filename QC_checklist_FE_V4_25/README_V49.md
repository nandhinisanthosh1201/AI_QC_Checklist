# V4.9 development build

Based on V4.8. Adds local enclosed suspended sink-face recovery (including an integrated sink adjacent to drawers), stacked single-door recovery using aligned enclosure, component ID, finish and pull evidence, and preservation of independently supported partial open spans after mixed-adjacency reconciliation. No FE tag or drawing ID is used as component recovery evidence.

## Validation
`python -m unittest test_v44 test_v46 test_v47 test_v48 test_v49 -v`: 29 tests passed. Five actual native PDF executions without OCR: test68 original (10 PASS, 0 FAIL, 2 existing FE associated, 2 unconfirmed candidates); test68 with FE text removed (8 PASS, 2 FAIL at required left sides); test55/56/57 native noFE (one correct missing FE flag each, opposite side PASS). The test68 redaction preserves all 7278 drawing paths; a 72 DPI render comparison found 131 changed pixels, all within FE text regions. Page review warnings persist. Test68 noFE is generated from original, not the raster test69.

## Limitations
Recovery is heuristic; local bracket/finish and open-below evidence is required, wall/adjacency is elevation-based, and full depth confirmation is not implemented. Stacked recovery has synthetic tests only. V4.7 dimension-axis filtering and V4.8 door screening are retained unchanged; extension line filtering, actual test70/71/72 reruns, raster detection, reception panels and full-project regressions remain unresolved. This is not a production release. No claim of all 24 sample passes. Native PDF runs do not invoke OCR; --no-ocr-dump only controls output, not OCR itself.
