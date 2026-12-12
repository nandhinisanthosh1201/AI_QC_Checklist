# V4.20 - identified stacked enclosure recovery

Changes: late evidence-gated recovery of individually identified, aligned cabinet compartments, before FE association; removal of nested duplicate toe-kick rectangles for the same cabinet end. The stack recovery does not use FE annotations or drawing-specific coordinates. It currently requires at least three distinct numeric component IDs, two confirmed cabinet seeds, floor-level termination, left wall evidence and pre-existing right-side exposure evidence. Neighbor context is inferred across the column; mirrored or mixed-exposure stacks, ID-less assemblies, seedless toe-kick detection and arbitrary arrangements are not covered by this new recovery path. Do not treat it as a general solution for every stacked cabinet.

Test86: four cabinet boxes, four original FE tags associated, 8/8 side checks PASS, one green toe-kick check with 0.500 inch setback. Overall REVIEW, because a dimension-text region is still an unconfirmed candidate. Visual inspection confirms four boxes and green toe kick.

Fresh native PDF runs: Test74,75,77,78,80,81,82,83,84,85,86 at 200 DPI with --no-ocr. Test80 and 81 are duplicate scenarios. Test84 and Test85 remain incomplete; Test85 has four unmatched FE tags. Test83 setback remains 0.255 inch. All 64 selected unit tests pass (58 prior, 6 added). This is not a complete production readiness validation. No separate FE-removed Test86 execution or mirrored-stack test was performed. Previous PDF tests are checks of selected expected behavior, not proof of complete accuracy.

Run: python run_qc.py "drawing.pdf" --out output --no-ocr --no-ocr-dump
Tests: python -m unittest test_v44 test_v46 test_v47 test_v48 test_v49 test_v410 test_v411 test_v413 test_v414 test_v415 test_v416 test_v418 test_v420 -v
