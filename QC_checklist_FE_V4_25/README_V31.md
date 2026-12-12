# FE V3.1 annotation correction

Run `python run_qc.py drawing.pdf --out output` as before.

Fix: translate each sampled side row (x,y) from elevation-local to sheet pixels exactly once, together with the existing cabinet and run bounding boxes. The markup renderer uses these samples for exposed-end revision clouds; V3.0 had left them local. Preserve owning view bounds and constrain label placement to nearby positions within that view when the label fits. No classification or FE decision rules changed.

Tested with actual Test 6 full-page input. Four missing-FE flags and six REVIEW checks retained. Visually verified corrected cloud positions. Labels can still overlap underlying drawing text or geometry in crowded views; collision checking considers other markup boxes and clouds, not all drawing ink. Test 28 input PDF was not available, only output screenshots. Full regression not performed in this release.
