"""30-day readmission logic, including index-admission eligibility rules (sql/03_kpi_views.sql)."""
from datetime import date

from conftest import enc

SCENARIO = [
    # A: readmitted on day 30 (counts); that readmission is itself an index, readmitted on day 31 (does not count)
    enc("E01", "P001", "2024-03-01", "2024-03-05"),
    enc("E02", "P001", "2024-04-04", "2024-04-08"),
    enc("E03", "P001", "2024-05-09", "2024-05-12"),
    # B: planned (elective) admission inside 30 days is ignored, the later unplanned one counts
    enc("E04", "P002", "2024-06-01", "2024-06-04"),
    enc("E05", "P002", "2024-06-10", "2024-06-12", source="ELECTIVE", drg="G08"),
    enc("E06", "P002", "2024-06-20", "2024-06-22"),
    # C: left against medical advice -> not an index stay, the return visit is an index stay
    enc("E07", "P003", "2024-07-01", "2024-07-03", disp="AMA"),
    enc("E08", "P003", "2024-07-05", "2024-07-08"),
    # D: died in hospital, E: transferred to another acute hospital -> not index stays
    enc("E09", "P004", "2024-08-01", "2024-08-04", disp="EXP"),
    enc("E10", "P005", "2024-08-01", "2024-08-03", disp="TRA"),
    enc("E10B", "P005", "2024-08-05", "2024-08-07"),
    # F: discharged inside the last 30 days before as-of -> follow-up incomplete, not an index stay
    enc("E11", "P006", "2024-12-10", "2024-12-12"),
    # G: still in house -> not an index stay
    enc("E12", "P007", "2024-12-20", None),
    # H: same-day readmission (day 0) counts
    enc("E13", "P008", "2024-03-01", "2024-03-03"),
    enc("E14", "P008", "2024-03-03", "2024-03-06"),
    # I: two readmissions -> index counted once, linked to the first
    enc("E15", "P009", "2024-09-01", "2024-09-03"),
    enc("E16", "P009", "2024-09-08", "2024-09-10"),
    enc("E17", "P009", "2024-09-13", "2024-09-15"),
    # J: outpatient visit after discharge is not a readmission
    enc("E18", "P010", "2024-10-01", "2024-10-04"),
    enc("E19", "P010", "2024-10-10", "2024-10-10", etype="OP", dept="F01-OPC", drg="A02", source="SCHEDULED"),
]


def _index(con):
    df = con.execute("SELECT encounter_id, readmit_30d, readmit_encounter_id, days_to_readmit FROM vw_readmission_index").df()
    return df.set_index("encounter_id")


def test_day_30_counts_day_31_does_not(build_small):
    idx = _index(build_small(encounters=SCENARIO))
    assert idx.loc["E01", "readmit_30d"] == 1 and idx.loc["E01", "days_to_readmit"] == 30
    assert idx.loc["E02", "readmit_30d"] == 0          # E03 is 31 days after E02's discharge


def test_planned_readmission_excluded(build_small):
    idx = _index(build_small(encounters=SCENARIO))
    assert idx.loc["E04", "readmit_encounter_id"] == "E06"
    assert idx.loc["E04", "days_to_readmit"] == 16


def test_index_exclusions(build_small):
    idx = _index(build_small(encounters=SCENARIO))
    for eid in ("E07", "E09", "E10", "E11", "E12"):     # AMA, expired, transfer, short follow-up, open stay
        assert eid not in idx.index, eid
    assert "E08" in idx.index and "E10B" in idx.index


def test_same_day_and_first_readmission_only(build_small):
    idx = _index(build_small(encounters=SCENARIO))
    assert idx.loc["E13", "readmit_30d"] == 1 and idx.loc["E13", "days_to_readmit"] == 0
    assert idx.loc["E15", "readmit_encounter_id"] == "E16"
    assert (idx.index == "E15").sum() == 1


def test_outpatient_visit_is_not_readmission(build_small):
    idx = _index(build_small(encounters=SCENARIO))
    assert idx.loc["E18", "readmit_30d"] == 0
    assert "E19" not in idx.index


def test_rate_matches_hand_count(build_small):
    idx = _index(build_small(encounters=SCENARIO))
    # index stays: E01 E02 E03 E04 E05 E06 E08 E10B E13 E14 E15 E16 E17 E18 = 14, readmitted: E01 E04 E05 (-> E06) E13 E15 E16 = 6
    assert len(idx) == 14
    assert idx.readmit_30d.sum() == 6


def test_demo_rate_plausible_and_complete_follow_up(demo_con):
    r = demo_con.execute("SELECT AVG(readmit_30d), MAX(discharge_date) FROM vw_readmission_index").fetchone()
    assert 0.08 < r[0] < 0.20
    assert r[1] <= date(2025, 12, 1)
