"""Parser checks on made-up rows in the layout of a KNRUHS allotment list."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from knruhs_cutoff_extractor import compute_closing_ranks, parse_allotment_text

ROUND_1 = """COLLEGE WISE ALLOTMENT LIST
COLL :: TEST - TEST MEDICAL COLLEGE, SOMEWHERE
1200 2400000001 CANDIDATE ONE OC M OPEN-GEN-P1
5000 2400000002 CANDIDATE TWO OC F OPEN-FEM-P1
9000 2400000003 CANDIDATE THREE OC M CAP OPEN-GEN-P1
COLL :: DEMO - DEMO MEDICAL COLLEGE
7000 2400000004 CANDIDATE FOUR BCB F BCB-FEM-P1
"""
ROUND_2 = """COLL :: TEST - TEST MEDICAL COLLEGE, SOMEWHERE
6500 2400000005 CANDIDATE FIVE OC M OPEN-GEN-P2
"""


def test_rows_keep_their_college_and_drop_names():
    rows = parse_allotment_text(ROUND_1, "r1")
    assert [(r["college_code"], r["rank"], r["category"]) for r in rows] == [
        ("TEST", 1200, "OC"), ("TEST", 5000, "OC"), ("TEST", 9000, "OC"), ("DEMO", 7000, "BCB")]
    assert "CANDIDATE" not in str(rows)


def test_closing_rank_is_worst_rank_over_rounds_without_quota_seats():
    rows = parse_allotment_text(ROUND_1, "r1") + parse_allotment_text(ROUND_2, "r2")
    oc = compute_closing_ranks(rows)[("TEST", "TEST MEDICAL COLLEGE, SOMEWHERE", "OC")]
    assert oc["regular"] == 6500 and oc["cap"] == 9000 and oc["n_regular"] == 3
    assert oc["sources"] == {"r1", "r2"}


def test_unknown_layout_gives_no_rows():
    assert parse_allotment_text("1 1 UR Some Institute MBBS Allotted", "x") == []
