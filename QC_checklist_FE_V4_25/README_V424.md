# V4.24 - architectural wall break and reference scope

Changes: recognize connected three-segment vertical break symbols with collinear vertical flanks; remove their diagonal strokes from cabinet evidence while retaining vertical lines. In a view with a confirmed break and multiple pale diagonal strokes, remove pale reference vectors from cabinet construction. Recover a low finished bench enclosure using a projecting cap, closed body and recessed floor-level base, independently of FE tags.

Limitations: pale filtering is view-level, not individual object-level, and may exclude active pale geometry in mixed views; bench recovery is scoped to these reference-background views. No generalized wall classification for all break styles is claimed. Bench plinth/resilient base applicability is not checked by cabinet-only toe-kick module. Test91 elevations 5 and 6 still have one missing-FE flag each and incomplete locker recovery. Full project regression pending.

Validation: selected 76 unit tests passed; Test91 6 PASS / 2 FAIL, four existing FE associated, two benches recovered. Test89 and Test90 rerun without OCR, 6 and 10 FE PASS respectively, no FE FAIL. Overall statuses retain other issues.
