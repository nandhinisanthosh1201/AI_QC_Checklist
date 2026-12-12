# FE V2.0 experimental vector-first hybrid

Install: `python -m pip install -r requirements.txt`
Run: `python run_qc.py drawing.pdf --out output_v2`
Original raster behavior: `python run_qc.py drawing.png --legacy --out output_legacy`
Original regression suite (legacy only): `python run_tests.py`.
New synthetic unit tests: `python -m unittest -v test_vector_v2`.
Reproduce YMCA diagnostic: `python test_ymca.py "path/to/YMCA.pdf" ymca_v2` (project-specific manually verified crop coordinates; not automatic view detection).

Native PDF text and straight stroked line/rectangle geometry are extracted and projected into existing pixel-space masks. Curves, fill-only paths and dashed structural paths are not reconstructed. Existing raster annotations, scale, floor, connected cells and FE rules remain in use. Raster fallback occurs when suitable H/V vectors or floor are missing. Text falls back to OCR only if no native text is extracted; mixed text/scans require further work.

V2 applies a conservative cabinet gate: rectangular enclosure coverage plus paired diagonals meeting boundary and shared-apex conditions, or an explicit shelf note. Material tags alone do not confirm cabinets. By-others door/window/mirror/glazing notes trigger uncertainty. Legacy propagation and housed-equipment promotion are disabled in V2, and panel-only candidates require review. Unresolved candidates suppress definitive missing-FE flags for that elevation. This is deliberate conservative behavior, not a complete component classifier. No automatic N/A, schedule parsing, ADA profile, full leader association, or floor-independent detection is implemented. Potential false negatives include dashed segmented swings, open shelving, handleless cabinets and ADA units.

YMCA diagnostic: seven manually cropped elevations, all seven completed with native vector geometry, all REVIEW, zero confirmed cabinets, zero FAIL flags. Legacy diagnostic reported nine cabinets, eight FAIL flags, six completed elevations. This is not a precision/recall improvement measurement; genuine positives and original OCR suite have not been validated. RapidOCR/ONNX unavailable in test environment. Two synthetic unit tests passed (native extraction, paired swing acceptance, exclusion, material-only rejection). Do not deploy autonomously.
