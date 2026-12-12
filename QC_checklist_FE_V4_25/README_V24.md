# V2.4 - Wall-side evidence and continuous end runs

C28: A full-height unlabelled wall-like cell (48 in minimum height, 2-14 in wide) reaching the floor, within 2 in of the cabinet end, plus a continuous narrow dark scribe/edge strip, creates WALL_CANDIDATE evidence. It replaces unsupported OPEN with UNKNOWN and routes the end to REVIEW, not PASS. Wall projection/depth must be confirmed from plan/section. Background wall finish alone is not sufficient. Equipment and confirmed cabinet adjacency are not overwritten.

C29: Consolidate vertically adjacent same-side runs only when their edge x, gap, cell width/height profiles, horizontal overlap, neighbour class and continuous narrow strip agree. Preserve member cabinet IDs and cell IDs in the report. Do not consolidate different profiles or equipment ends. This is a provisional continuous end-panel hypothesis, not proof of construction or depth. The grouping may still need correction where multiple panels share a line. Cabinet summary uses all member IDs. No FE text is used for either decision.

Thresholds are experimental; no project/page-specific classifier exceptions. The existing V2.3 cabinet classifier is unchanged. Test crop coordinates are supplied to the test runner only.

## Repeatable tests

```
python -m unittest -v test_vector_v2 test_v21 test_v22 test_v23 test_v24
python test_single.py test1_without_FE.pdf out_test1
python test_single.py test2_without_FE.pdf out_test2 .025,.28,.54,.96
```

24 synthetic tests passed. Test 1 north: 2 FAIL, 2 PASS, unchanged; west side view remains REVIEW. Test 2: 5 candidate groups, 8 end runs, 2 FAIL (right), 4 PASS (internal), 2 REVIEW (left wall candidates); one unconfirmed cell remains. Original DGS page 42: 2 FE tags matched, 6 PASS, 2 REVIEW, zero FAIL, no unassigned FE tags. The bottom group includes a row of lockers above the base doors; physical segmentation and grouping remain provisional. Both expected right-side locations are covered, but a count match alone does not establish general accuracy. Full-project regression, independent ground truth, plan mapping, full-page automatic extraction, and wall-side PASS confirmation remain pending.
