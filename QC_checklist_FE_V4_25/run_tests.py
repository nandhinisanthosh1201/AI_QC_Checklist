"""Regression test: py run_tests.py   (runs every sample drawing and checks the expected result)"""
import contextlib
import io
import sys

from fe_qc.pipeline import run

# drawing -> (expected overall status, {(cabinet_face, zone/tier, status) that must appear})
EXPECTED = {
    "elevation_north_breakout_122.png": ("PASS", {("left", "BASE", "PASS"), ("right", "BASE", "PASS")}),
    "test_missing_right_FE.png": ("FAIL", {("left", "BASE", "PASS"), ("right", "BASE", "FAIL")}),
    "test_left_wall.png": ("PASS", {("right", "BASE", "PASS")}),
    "elevation_east_break_room_115.png": ("PASS", {("left", "UPPER", "PASS"), ("left", "MID", "PASS"),
                                                     ("left", "BASE", "PASS"), ("right", "MID", "PASS")}),
    "test_break_room_missing_base_FE.png": ("FAIL", {("left", "BASE", "FAIL")}),
    "test_break_room_missing_mw_FE.png": ("FAIL", {("right", "MID", "FAIL")}),
    # hi-res scan with every FE removed: fridge-side ends, open microwave right end, visible upper bottoms
    "test_without_FE.png": ("FAIL", {("left", "UPPER", "FAIL"), ("left", "MID", "FAIL"),
                                     ("right", "MID", "FAIL"), ("left", "BASE", "FAIL")}),
    # glass-door uppers, stacked-fraction dimensions, side section cuts, knee space under the sink
    # ("OPEN TO WALL": both ends beside it exposed), no FE tags
    "nurse_1111_elevation.png": ("FAIL", {("left", "UPPER", "FAIL"), ("left", "BASE", "FAIL"),
                                          ("right", "BASE", "FAIL"), ("right", "UPPER", "PASS"),
                                          ("right", "BASE", "PASS")}),
    # tall / stacked cabinets, 35 11/16" fraction dimensions, knee space, wall finish beside a tall
    # cabinet: FE only at the tall cabinet's left end next to the wall finish and beside the knee space
    "classroom_FE.png": ("FAIL", {("left", "UPPER", "FAIL"), ("left", "MID", "FAIL"),
                                  ("right", "BASE", "FAIL"), ("left", "BASE", "FAIL")}),
    # section bubble C's line runs down through the 24" opening: no FE on the bubble line, FE on the
    # real cabinet ends beside the opening; view title above the drawing belongs to another view
    "break_room_elevation.png": ("FAIL", {("left", "UPPER", "FAIL"), ("left", "BASE", "FAIL"),
                                          ("right", "BASE", "FAIL")}),
    # wall paneling under a TV with section bubbles (MW14, no dot) is not a cabinet; base cabinet's
    # right end beside "EQUIPMENT BY OTHERS" needs FE
    "bw_conference_FE.png": ("FAIL", {("right", "BASE", "FAIL")}),
    # wall return / reveal strips drawn in thin grey at the left: wall covers the end, no FE there;
    # fraction digits and bubble stubs under the floor must not upset the scale
    "lobby_108_FE.png": ("FAIL", {("left", "BASE", "PASS"), ("right", "BASE", "FAIL"),
                                  ("left", "BASE", "FAIL"), ("right", "BASE", "PASS")}),
    # low-res (882 px) drawing checked against the reviewer's corrected version: tall pantry split
    # only by shelf marks = ONE cabinet (one FE beside the fridge); fridge end panel faces; inner
    # faces of the end panels under the sink base ("OPEN TO WALL"); 11-31x appliances by others;
    # hood / tile wall are not cabinets; waterfall by others covers the right end
    "community_room_FE.png": ("PASS", {("right", "UPPER", "PASS"), ("right", "MID", "PASS"),
                                       ("left", "BASE", "PASS"), ("right", "BASE", "PASS")}),
    "community_room_without_FE.png": ("FAIL", {("right", "UPPER", "FAIL"), ("right", "MID", "FAIL"),
                                               ("left", "BASE", "FAIL"), ("right", "BASE", "FAIL")}),
    # cropped sheet, no view title (a note "PER DETAIL 13/A10.12" is not a view title); sloped
    # ceiling lines above the tall cabinet are not door swings; the tall unit's upper box sits on its
    # lower box (joint runs through the end panel) - FE on each; PL-B leg panel under the countertop
    # with OPEN TO WALL beside it - FE on both faces
    # higher-res crop of the community room: bubbles F / A / B cut off by the sheet top (their lines
    # must not split the plenum into "cabinets"); a vertical 4" toe-kick label beside the floor line;
    # hardware tags H-7.1 / H-8.0 are not sheet refs; 11-31A under a grey countertop is open upward
    # but its label still names it. Total FE count not fixed yet (reviewer says 10, 9 confirmed).
    "community_1_without_fe.png": ("FAIL", {("right", "UPPER", "FAIL"), ("right", "MID", "FAIL"),
                                            ("left", "BASE", "FAIL"), ("right", "BASE", "FAIL")}),
    # vertical dimensions + wall section left of the elevation are not open space (beyond the 144" VIF
    # wall-to-wall dimension); grey carts EQS0110 / BIN0173 / WP-P1 wall area is not a cabinet;
    # FIXED = fixed shelf; full-depth unit on leg panels: top box side proud of the shallow uppers,
    # leg panel outer face, inner faces at OPEN TO WALL; base right end beside BIN0173
    "alcove_without_fe.png": ("FAIL", {("left", "UPPER", "FAIL"), ("right", "BASE", "FAIL"),
                                       ("left", "MID", "FAIL"), ("right", "MID", "FAIL")}),
    # 24" clearance holds EQ-1 BY OTHERS (equipment, not a cabinet): base left end beside it and right
    # end at OPEN TO WALL need FE; uppers split by the 4 x 20 5/8 EQ chain above the elevation
    "med_prep_without_fe.png": ("FAIL", {("left", "BASE", "FAIL"), ("right", "BASE", "FAIL")}),
    # base left end beside the wall finish / door needs FE (the reviewer's FE copy had it there);
    # base right end against COLUMN BY OTHERS is covered like a wall (a column is not equipment)
    "treatment_without_fe.png": ("FAIL", {("left", "BASE", "FAIL"), ("right", "BASE", "PASS")}),
    "lounge_without_FE.png": ("FAIL", {("right", "UPPER", "FAIL"), ("right", "BASE", "FAIL"),
                                       ("left", "BASE", "FAIL")}),
    # side unit beyond the 143" VIF wall (still millwork, not wall): its two 1 1/2" end panels run on
    # below the FIXED shelf box to the floor with OPEN TO WALL between -> both faces of each leg need
    # FE; MW6.4 bubbles are sheet refs, not a microwave; base right end at the open cart area
    "alcove_264_without_fe.png": ("FAIL", {("right", "BASE", "FAIL"), ("left", "MID", "FAIL"),
                                           ("right", "MID", "FAIL")}),
}

# exact number of FE NEEDED (FAIL) marks per drawing - catches extra, wrong marks
FAIL_COUNT = {"elevation_north_breakout_122.png": 0, "test_missing_right_FE.png": 1, "test_left_wall.png": 0,
              "elevation_east_break_room_115.png": 0, "test_break_room_missing_base_FE.png": 1,
              "test_break_room_missing_mw_FE.png": 1, "test_without_FE.png": 4,
              "nurse_1111_elevation.png": 4, "classroom_FE.png": 4,
              "break_room_elevation.png": 4, "bw_conference_FE.png": 1, "lobby_108_FE.png": 2,
              "community_room_FE.png": 0, "community_room_without_FE.png": 9,
              "lounge_without_FE.png": 5, "alcove_without_fe.png": 5,
              "med_prep_without_fe.png": 2,
              "treatment_without_fe.png": 1, "alcove_264_without_fe.png": 5}


def main():
    ok = True
    for name, (want, must) in EXPECTED.items():
        with contextlib.redirect_stdout(io.StringIO()):
            rep = run(f"samples/{name}", "output", legacy=True)
        got = rep["overall_status"]
        seen = {(s["cabinet_face"], s["tier"], s["status"]) for p in rep["pages"]
                for e in p["elevations"] for s in e["side_checks"]}
        missing = must - seen
        n_fail = sum(s["status"] == "FAIL" for p in rep["pages"] for e in p["elevations"] for s in e["side_checks"])
        passed = got == want and not missing and n_fail == FAIL_COUNT.get(name, n_fail)
        ok &= passed
        print(f"{'OK  ' if passed else 'FAIL'} {name:<40} overall={got:<8} expected={want}"
              + (f"  missing={sorted(missing)}" if missing else "")
              + (f"  FE NEEDED marks={n_fail} expected={FAIL_COUNT[name]}" if n_fail != FAIL_COUNT.get(name, n_fail) else ""))
    print("ALL TESTS PASSED" if ok else "SOME TESTS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
