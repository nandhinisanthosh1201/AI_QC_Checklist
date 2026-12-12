# V4.11 development release

Adds a distinct DOOR / DOOR_CANDIDATE classification via door_v411.py. Explicit door evidence excludes doors; a floor-reaching swing face with no independent cabinet evidence and adjacent repetitive panel geometry is classified as a probable reception gate. The raster heuristic is not proof of a physical door and can be confused by other repetitive panel assemblies. Unsupported candidates retain classification review. Door cells are retained for adjacency sampling (unknown rather than assumed open); they are not cabinet units or tinted cabinet/unknown cells. Existing drawing ink is preserved, including old QC annotations embedded in input PDFs.

Validation: 37 unit tests passed; Test73 at 90 dpi without OCR: cell 52 classified DOOR / EXCLUDED_GATE, no new gate pixels in markup compared with resized input, no gate cabinet or FE side checks. One unrelated cabinet candidate remains, overall REVIEW. Test59: zero cabinets and side checks, overall REVIEW. Test68_noFE: 10 sides, 8 PASS, 2 FAIL (expected missing left FE on cabinet and vanity), overall FAIL with unrelated candidate warnings. No full regression claimed. Native clean reception-gate drawings and other gate/panel variants remain necessary to establish generalization. 

Run: python run_qc.py drawing.pdf --out output --no-ocr --no-ocr-dump
