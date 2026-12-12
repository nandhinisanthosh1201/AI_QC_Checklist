# V3.2 experimental - toe kick validation

Run `pip install -r requirements.txt`, then `python run_qc.py input.pdf --out output`.
Adds independent toe kick FE and nominal 0.5 inch setback checks, with green PASS, red FAIL and orange REVIEW markup. Provisional tolerance: +/- 1/16 inch. Annotated PDF is raster-based. Existing cabinet FE logic retained.
Initial Test 6 execution completed; full regression and correctly tagged green-highlight validation remain pending. Geometry and scale uncertainty require review.
