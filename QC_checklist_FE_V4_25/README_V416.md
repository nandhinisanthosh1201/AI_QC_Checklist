# V4.16
- Toe-kick eligibility no longer depends on BASE/TALL zone.
- Base enclosure recovery permits inset horizontal internal divisions covering the central 76% of the cabinet, with continuous outer rails and a closed floor-level strip still required.
- Recovered cell IDs are removed from unconfirmed candidate list.
- Existing FE side exposure is retained during expansion; no project coordinates used.
- Test83 recovers 27.2-inch cabinet and detects toe kick; setback remains REVIEW (0.255 in), FE missing is FAIL.
- Fully independent unmatched toe-kick markup is not implemented; a cabinet candidate is still required for FE association. No change to tall zone classification.
- Run: python run_qc.py drawing.pdf --out output --no-ocr --no-ocr-dump
- Unit suite: python -m unittest test_v44 test_v46 test_v47 test_v48 test_v49 test_v410 test_v411 test_v413 test_v414 test_v415 test_v416
