"""LOS maths, bed-day census grain and census reconciliation."""
from datetime import date

import pytest

from conftest import enc


def test_los_across_leap_day_and_year_end(build_small):
    con = build_small(encounters=[enc("E1", "P001", "2024-02-27", "2024-03-02"),
                                  enc("E2", "P002", "2024-12-30", "2025-01-02")],
                      as_of=date(2025, 1, 31))
    los = dict(con.execute("SELECT encounter_id, los_days FROM fact_encounter").fetchall())
    assert los == {"E1": 4, "E2": 3}       # 27, 28, 29 Feb, 1 Mar midnights / 30, 31 Dec, 1 Jan
    days = [r[0] for r in con.execute("SELECT census_date FROM fact_bed_day WHERE encounter_id = 'E2' ORDER BY 1").fetchall()]
    assert days == [date(2024, 12, 30), date(2024, 12, 31), date(2025, 1, 1)]


def test_open_stay_has_no_los_but_occupies_beds_through_as_of(build_small):
    con = build_small(encounters=[enc("E1", "P001", "2024-12-29", None)])
    assert con.execute("SELECT los_days FROM fact_encounter").fetchone()[0] is None
    assert con.execute("SELECT COUNT(*) FROM fact_bed_day").fetchone()[0] == 3   # 29, 30, 31 Dec


def test_los_oe_is_ratio_of_sums(build_small):
    con = build_small(encounters=[enc("E1", "P001", "2024-05-01", "2024-05-09", drg="G01"),   # 8 / 4 = 2.0
                                  enc("E2", "P002", "2024-05-02", "2024-05-03", drg="G08")])  # 1 / 2 = 0.5
    oe = con.execute("SELECT SUM(los_days) / SUM(expected_los_days) FROM vw_los_monthly").fetchone()[0]
    assert oe == pytest.approx(9 / 6)           # not the average of ratios (1.25)
    alos = con.execute("SELECT SUM(los_days) * 1.0 / SUM(discharges) FROM vw_los_monthly").fetchone()[0]
    assert alos == pytest.approx(4.5)


def test_midnight_census_and_occupancy(build_small):
    con = build_small(encounters=[enc("E1", "P001", "2024-06-01", "2024-06-03"),
                                  enc("E2", "P002", "2024-06-02", "2024-06-02", etype="OP", dept="F01-OPC", drg="A02"),
                                  enc("E3", "P003", "2024-06-02", "2024-06-05")])
    c = con.execute("""SELECT midnight_census, occupancy_rate FROM vw_census_daily
                       WHERE dept_id = 'F01-MED' AND census_date = DATE '2024-06-02'""").fetchone()
    assert c[0] == 2 and c[1] == pytest.approx(0.2)    # OP visit never occupies a bed, 10 staffed beds
    assert con.execute("SELECT midnight_census FROM vw_census_daily WHERE dept_id = 'F01-MED' AND census_date = DATE '2024-06-03'").fetchone()[0] == 1


def test_demo_census_reconciles(demo_con):
    beds = demo_con.execute("SELECT COUNT(*) FROM fact_bed_day").fetchone()[0]
    mid = demo_con.execute("""SELECT SUM(date_diff('day', admit_date, COALESCE(discharge_date, DATE '2026-01-01')))
                              FROM fact_encounter WHERE encounter_type = 'IP'""").fetchone()[0]
    assert beds == mid
