# FE Checklist V2.2 - exposure evidence gate

Experimental release. The objective is to detect missing FE on exposed cabinet ends, not on concealed wall-side ends. Cabinet candidate validation remains V2.1.

## Changes (C19-C25)
- `end_v22.py`: first adjacent non-trim region is evaluated using local semantic evidence. Bare OUTSIDE, geometry-only WALL, PANEL and OPEN classifications become UNKNOWN. Explicit structural labels and finished-panel labels are required for wall/panel classification. Equipment detection and existing cabinet adjacency remain supported. This is not plan-verified physical wall detection.
- `pipeline.py`: VIF-derived boundaries are recorded but no longer used to overwrite cell classes in strict mode. Uses strict adjacency and interval evaluation; stores `adjacency_intervals`, `edge_coverage`, and `continuous_exposure_in` in JSON.
- `sides.py`: strict row sampling retains UNKNOWN rows instead of skipping them. Legacy mode keeps original neighbor logic.
- `end_v21.py`: local unknown rows need not suppress a supported continuous exposed segment. Existing crop, scale and tag ambiguity safeguards remain.
- Continuous exposure of at least 4 inches triggers the requirement; disconnected short segments are REVIEW rather than summed. This interpretation needs engineering approval. Cabinet adjacency remains a 2D inference, not confirmed depth concealment. No new project-specific classification rules based on page numbers were added.

## Run
```
python -m pip install -r requirements.txt
python run_qc.py drawing.pdf --out output_v22
python -m unittest -v test_vector_v2 test_v21 test_v22
```
Diagnostic scripts `test_ymca.py`, `test_dgs.py`, `test_stanyan.py` accept a PDF path and output directory. They use fixed reference crop coordinates and native text; do not represent automatic full-PDF extraction or OCR tests. Stanyan's broad crops may contain schedules, notes or other views.

## Results (native-text diagnostic)
54 crops attempted: YMCA 7, DGS 30, Stanyan 17. 176 end checks: 44 PASS, 19 FAIL, 113 REVIEW. DGS: 100 ends, 20 PASS, 7 FAIL, 73 REVIEW. Stanyan: 76 ends, 24 PASS, 12 FAIL, 40 REVIEW. YMCA: 0 detected cabinet units. All 16 synthetic test methods passed. No wall-side end was conclusively classified in the project output; independent ground truth and OCR/automatic crop validation are pending. Missing FE flags are provisional.

Next: independently label wall/open ends, link plans and sections to the elevation, verify side-wall projection and depth, improve unlabeled wall recognition, and trace FE leaders. Do not release for autonomous QC until precision/recall and false wall-side markup rates are measured.
