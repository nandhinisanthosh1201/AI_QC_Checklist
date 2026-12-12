# V4.6 development build
Adds conservative double-line wall adjacency for all cabinet tiers and N/A for explicitly non-elevation sheets. Retains V4.4 continuation and V4.5 vanity detection. No project-specific coordinates in engine.
Run: python run_qc.py drawing.pdf --out output
Tests: python -m unittest test_v44 test_v46 (8 passed).
Actual vector regression: test49 9 pass/3 fail (unverified ground truth); test50 N/A; original51 17 pass/1 fail (new vanity flag); original52 9 pass/1 fail (reported left upper still fails); original53 8 pass/0 fail, two unmatched FE tags; original55-57 each 2 pass, review warnings; noFE55-57 each 1 pass/1 correct missing FE flag. Raster test54 and raster inputs not validated: RapidOCR missing. Wall rule is synthetic-tested only. No full-set regression completed. Not production ready.
