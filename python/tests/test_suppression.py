"""Small-cell suppression (n < 11) in the rpt_* views published to Tableau."""
from conftest import enc


def _stays(prefix, n, n_readmit, month="03"):
    """n index stays in F01-MED discharged in the given month, n_readmit of them readmitted 5 days later."""
    out = []
    for i in range(n):
        pid = f"P{i + 1:03d}"
        out.append(enc(f"{prefix}{i:02d}", pid, f"2024-{month}-01", f"2024-{month}-04"))
        if i < n_readmit:
            out.append(enc(f"{prefix}R{i:02d}", pid, f"2024-{month}-09", f"2024-{month}-11", dept="F01-SURG"))
    return out


def _row(con, dept="F01-MED"):
    return con.execute(f"""SELECT index_stays, readmissions, readmission_rate, is_suppressed
                           FROM rpt_readmission_unit_quarter WHERE dept_id = '{dept}' AND year_quarter = '2024-Q1'""").fetchone()


def test_ten_index_stays_suppressed(build_small):
    assert _row(build_small(encounters=_stays("A", 10, 0))) == (None, None, None, True)


def test_eleven_index_stays_zero_readmissions_shown(build_small):
    assert _row(build_small(encounters=_stays("A", 11, 0))) == (11, 0, 0.0, False)


def test_small_numerator_suppresses_count_and_rate(build_small):
    idx, readm, rate, sup = _row(build_small(encounters=_stays("A", 30, 3)))
    assert idx == 30 and readm is None and rate is None and sup


def test_large_cells_published(build_small):
    idx, readm, rate, sup = _row(build_small(encounters=_stays("A", 40, 12)))
    assert (idx, readm, sup) == (40, 12, False) and abs(rate - 0.3) < 1e-9


def test_demo_rpt_views_expose_no_small_cells(demo_con):
    checks = {
        "rpt_readmission_unit_quarter": "index_stays BETWEEN 1 AND 10 OR readmissions BETWEEN 1 AND 10",
        "rpt_readmission_drg_facility": "index_stays BETWEEN 1 AND 10 OR readmissions BETWEEN 1 AND 10",
        "rpt_los_drg_facility_month": "discharges BETWEEN 1 AND 10",
        "rpt_satisfaction_unit_month": "responses BETWEEN 1 AND 10",
    }
    for view, cond in checks.items():
        assert demo_con.execute(f"SELECT COUNT(*) FROM {view} WHERE {cond}").fetchone()[0] == 0, view
    assert demo_con.execute("SELECT COUNT(*) FROM rpt_los_drg_facility_month WHERE is_suppressed").fetchone()[0] > 0
