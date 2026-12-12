"""Tunable settings and keyword lists. Edit these to match drawing style and client standards."""

# ---- line extraction (pixel values on a 0-255 grey image) ----
STRUCT_DARK_MAX = 120      # darker than this and not coloured = cabinet / wall linework
INK_MAX = 200              # anything darker than this is ink (incl. grey "by others" lines)
COLOR_DIFF = 60            # |B-R| or |G-R| above this = coloured (blue blocking etc.), ignored
MIN_LINE_PX = 15           # shortest straight run treated as a drawn line
GREY_SOLID_MIN_PX = 40     # solid grey lines at least this long also bound cells (dashes never are)
DASH_GAP_PX = 7            # gaps up to this are bridged so dashed black lines still close cells

# a floor line with one dimension number next to it is still the floor if this many verticals end on it
FLOOR_MIN_ENDS_WITH_LABEL = 3

# a line starting within this many px of the sheet top comes from a bubble cut off by the sheet edge
SHEET_EDGE_PX = 25

# a VIF (wall-to-wall) dimension line must match its number within this fraction
WALL_DIM_TOL = 0.04
WALL_DIM_SLACK_IN = 1.5

# ---- sizes in inches (converted with the scale read from the dimension strings) ----
FALLBACK_PX_PER_IN = 3.4   # used only if no dimension string can be paired with extension lines
TRIM_MAX_IN = 2.0          # cells thinner than this: countertop edge, toe line, double line -> TRIM
PANEL_MAX_IN = 4.0         # narrow + tall cells -> finished PANEL
PANEL_MIN_H_IN = 24.0
WALL_MAX_IN = 14.0         # narrow + very tall cells without cabinet marks -> WALL
WALL_MIN_H_IN = 48.0
NEIGHBOR_REACH_IN = 4.0    # how far across an edge to look for the neighbour
EQUIP_LABEL_REACH_IN = 36.0  # equipment label in open space this close beside a cabinet end names it
BOTTOM_EXPOSED_KINDS = ("OPEN",)  # upper-cabinet bottom needs FE when this is below it
# sheet / detail references in callout bubbles (MW2.2, A7.207) - never equipment or cabinet tags
# sheet ref without a dot (MW14, A7): only a bubble when a 1-2 character bubble label sits above it
SHEET_REF_NODOT_PATTERN = r"^[A-Z]{1,3}\d{1,3}$"
SHEET_REF_PATTERN = r"^[A-Z]{1,3}-?\d{1,2}\.\d{1,3}$"
UPPER_MIN_BOTTOM_AFF_IN = 52   # box bottom this high = wall-hung UPPER (uppers hang ~54"+; MW openings ~49")
# finished bottoms of upper cabinets: off (bottoms are not tagged FE). True = flag visible bottoms
CHECK_UPPER_BOTTOMS = False
# a gap beside a cabinet end narrower than this, closed by a full-height line, is a wall return /
# reveal / scribe strip (wall covers the end), not open space
WALL_GAP_MAX_IN = 3      # scribe / reveal strips are ~1-2"; a 6 11/16" CLR gap is real open space
WALL_LINE_MIN_IN = 36
EXPOSED_MIN_IN = 4.0      # open/equipment length along a cabinet end needed to require FE
MIN_EXPOSED_IN = 1.5       # exposed length below this along a side is ignored
PARTIAL_DECIDE_IN = 6.0    # partly exposed side: >= this exposed -> treat as exposed (with FE-09 note)
FE_SEARCH_IN = 8.0         # an FE tag must be within this distance of the cabinet edge
OPEN_MIN_AREA_IN2 = 600    # unmarked cell bigger than this is open space, smaller is UNKNOWN
TOE_KICK_MAX_IN = 6.0      # strip on the floor up to this high = toe kick (TRIM)
ZONE_SPLIT_AFF_IN = (36.0, 60.0)  # box centre below 36" AFF = BASE, 36-60" = MID, above = UPPER
SWING_MIN_FRAC = 0.35      # diagonal ink length / smaller cell side to count as door/drawer swing
COUNTER_PANEL_TOP_AFF_IN = (24.0, 42.0)  # leg / end panel carrying a countertop: top at counter height
COUNTER_RUN_MIN_IN = 12.0
LEG_PAST_CABINET_IN = 12.0  # end panel running this far below the cabinets beside it = a leg panel
LEG_EXPOSED_MIN_IN = 12.0  # its outer face needs FE when open along at least this length  # countertop line from the panel top at least this long
BARRIER_STRIP_MIN_IN = 48.0  # thin strip this long (ceiling band, countertop) stops cabinet spreading
HATCH_MIN_STROKES = 3      # this many parallel diagonals, all one slope, in a box at the ceiling = sloped
                           # ceiling / soffit lines, not a door swing (a swing has both slopes)

# ---- client standard for FE-07 / FE-08: "REQUIRED", "NOT_REQUIRED" or "VERIFY" ----
CLIENT_STD_REMOVABLE_EQUIPMENT = "REQUIRED"   # e.g. refrigerator can be pulled out -> side visible
CLIENT_STD_PERMANENT_EQUIPMENT = "REQUIRED"

# ---- OCR text patterns (regex, upper-case) ----
FE_PATTERNS = [r"^F\.?E\.?$", r"^FIN(ISHED)?\.?\s*END$", r"^F\.?E\.?\s*\(?(L|R|LH|RH)\)?$"]
VIEW_TITLE_PATTERN = r"\b(ELEVATION|PLAN|SECTION|DETAIL)\b"
# a reference to a view in a note, not a view title: PER / SEE / REFER TO DETAIL, or a sheet ref 13/A10.12
VIEW_REFERENCE_PATTERN = (r"\b(PER|SEE|REFER(\s*TO)?|AS\s*SHOWN\s*(IN|ON)|SIM(ILAR)?\s*TO)\s+"
                          r"(DETAIL|SECTION|ELEVATION|PLAN)\b|\d+\s*/\s*[A-Z]{1,3}-?\d")
REQUIRED_VIEWS = ["ELEVATION"]
HELPFUL_VIEWS = ["PLAN", "SECTION"]
CONTINUATION_PATTERNS = [r"CONTINUATION", r"MATCH\s*LINE", r"\bREFER TO\b", r"\bCONT(\.|INUED)\b"]

# text found inside a cell -> what the cell is
OPEN_AREA_PATTERNS = [r"WALL\s*FINISH", r"BACKSPLASH", r"\bTV\b", r"\bMIRROR\b", r"WHITE\s*BOARD",
                      r"TACK\s*BOARD", r"\bGWB\b", r"\bPAINT(ED)?\s*WALL",
                      # knee space / open below a counter or sink (cabinet ends beside it are exposed)
                      r"OPEN\s*TO\s*(THE\s*)?WALL", r"OPEN\s*(BELOW|UNDER)", r"KNEE\s*(SPACE|CLEAR)",
                      r"^OPEN$", r"\bTILE\b",
                      r"\bWP-?[A-Z]{0,2}\d"]            # WP-P1 = wall protection / wall panel by others
# 11-31A = spec section 11 (Equipment); 11 31 = appliances (fridge, range, DW, hood) by others
REMOVABLE_EQUIPMENT_PATTERNS = [r"\b11-[0-9A-Z]{2}", r"\bEQUIPMENT\b", r"\bAPPLIANCE", r"\bREF(-?\d+)?\b", r"REFRIG", r"FRIDGE", r"FREEZER", r"ICE\s*MACHINE",
                                r"\bCART\b", r"\bUC\s*REF", r"WINE", r"FREESTANDING", r"REMOVABLE",
                                r"\bTRASH\b", r"\bWASTE\b", r"RECYCL",
                                # equipment tags / schedule numbers: EQ-1, EQS0110 (equipment), BIN0173 (bin)
                                r"\bEQS?-?\d+", r"\bBIN-?\d{2,}"]
PERMANENT_EQUIPMENT_PATTERNS = [r"\bDW(-?\d+)?\b", r"DISHWASHER", r"\bRANGE\b", r"\bOVEN\b",
                                r"\bMW(-?\d+)?\b", r"MICROWAVE", r"WATER\s*HEATER",
                                r"ELEC(TRICAL)?\s*PANEL"]
# building structure beside a cabinet end: it covers the end like a wall does (no FE)
WALL_LABEL_PATTERNS = [r"\bCOLUMN\b", r"\bCHASE\b", r"\bPILASTER\b", r"\bFUR(R)?(ED|ING)?\s*(OUT|DOWN|WALL)\b"]
CABINET_TEXT_PATTERNS = [r"^ADJ\.?$", r"^PL-?[A-Z0-9]+$", r"^WD-?[A-Z0-9]+$", r"^PT-?[A-Z0-9]+$",
                         r"^SHELF$", r"^ADJ\s*SHELF",
                         r"^FIX(ED|\.)?(\s*SHELF)?$"]   # 'FIXED' = fixed shelf, not equipment


# ---- V4.0 generalized end-exposure resolver ----
V40_SCALE_TOLERANCE = 0.30      # reject a measured scale more than 30% away from the title scale
V40_WALL_GAP_IN = 2.75          # filler / scribe gap still counted as "against the wall"
V40_PROBE_IN = 36.0             # how far beyond a cabinet end to look for evidence
V40_CONTINUE_IN = 4.0           # box top+bottom lines must continue this far past an edge
V40_LINE_TOL_IN = 0.75          # y tolerance when matching a box line
V40_DARK_MAX = 0.45             # vector stroke grey level counted as solid millwork/wall line
