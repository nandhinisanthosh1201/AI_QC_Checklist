# V2.6 - standalone drawer stack and bounded clearance

C35-C38: recover a three-face vertical drawer stack using repeated, centered paired native pull lines, aligned cell boundaries, two short upper faces and base-height assembly. Explicit equipment and other classified regions are excluded. Existing cabinet grouping combines the recovered cells. No FE tags or project IDs are used as evidence.
C39: for recovered stacks only, an otherwise unknown side can become OPEN when a farther vertical elevation boundary, floor line, nearby wall-finish note and clear intervening corridor support it. Range 4-36 inches, not a general wall-depth proof. Existing wall candidate overrides remain intact.
C40: markup header reports REVIEW for no checks or unresolved issues unless a FAIL takes precedence.

Actual tests (manually selected native-vector crops): Test 1 north 2 FAIL / 2 PASS, west REVIEW; Test 2 2 FAIL / 4 PASS / 2 REVIEW; Test 3 3 FAIL / 2 PASS / 2 REVIEW; corrected Test 4 2 FAIL / 0 REVIEW; original Test 4 2 PASS / 0 FAIL. 32 synthetic tests passed. Nine expected missing FE locations matched across four samples. These are development samples, not independent accuracy measurements.

Limitations: upper cabinet side view in Test 4 remains unclassified; wall depth and panel continuity not independently established. Clearance uses elevation geometry only. Three-face pull pattern will not cover every drawer style. Full-page/OCR and wider project regression pending. The previous incorrect Test 4 input is excluded. No master Word/Excel update in this release.

Run: python run_qc.py drawing.pdf --out output
Unit tests: python -m unittest -v test_vector_v2 test_v21 test_v22 test_v23 test_v24 test_v25 test_v26
