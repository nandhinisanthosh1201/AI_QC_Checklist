# V2.3 - bounded assembly recovery
C26: Recover only originally cabinet-classified, enclosed vector faces with opposing raster diagonal evidence, aligned top/bottom, similar dimensions and a directly validated neighbour (maximum two hops). Blank faces and excluded by-others regions are not promoted. Thresholds experimental.
C27: Repair at most 0.5 inch of UNKNOWN sampling at a same-tier reciprocal cabinet joint, with matching edges and heights and confirmed neighbour cell IDs. Never repair OPEN or DEPTH rows. Elevation-only depth remains unverified.
Test1 north original: 2 cabinets, 4 PASS (2 exposed ends with FE, 2 internal sides). Simulated missing FE (FE text tokens filtered after extraction; original geometry unchanged): 2 FAIL external ends, 2 PASS internal sides. West side view remains REVIEW. No full cross-project regression or independent depth verification performed.
Run: python run_qc.py drawing.pdf --out output_v23
Targeted test: python test_single.py test1.pdf output_test
Simulated missing tags: python test_single_no_fe_simulated.py test1.pdf output_no_fe
Unit tests: python -m unittest -v test_vector_v2 test_v21 test_v22 test_v23
