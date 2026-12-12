# V4.10 local floor door screening

In untitled raster sheets, the global floor can belong to another elevation. A local baseline extending beyond both sides of a swing-face candidate is now considered by the door screening gate. It only establishes possible door status, not confirmed door identity. Such candidates are removed from cabinet FE checks and held for manual review. Native vector screening is unchanged.

`python run_qc.py drawing.pdf --out output --no-ocr --dpi 90 --no-ocr-dump` disables OCR and FE template recovery; native text is retained. 90 DPI is a diagnostic setting, not a calibrated production scale. Default remains 200 DPI. `--no-ocr-dump` alone does not disable OCR.

Regression: 33 synthetic unit tests passed. Test73 raster at 90 DPI: candidate 52, bbox [485,154,582,253], held as DOOR_OR_CABINET_REVIEW; no FE side checks on this candidate. One other cabinet candidate remains with two REVIEW side checks. Test68 native FE-removed: 8 PASS, 2 expected missing-FE FAIL (left base and vanity). Original raster input contains old QC marks. Full regression, affirmative raster door classification, calibrated scale, view isolation, and prior V4.9 limitations remain outstanding.
