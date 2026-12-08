"""Data-quality gate (sql/04_dq_checks.sql) and staging quarantine (sql/00_staging.sql)."""
from conftest import enc


def claim(cid, eid, billed=1000, allowed=500, paid=450, denied=0, reason=None):
    return {"claim_id": cid, "encounter_id": eid, "payer_id": "P01", "submit_date": "2024-03-10",
            "adjudication_date": "2024-03-30", "closed_date": "2024-03-30", "billed_amount": billed,
            "allowed_amount": allowed, "paid_amount": paid, "claim_status": "DENIED" if denied else "PAID",
            "initial_denial_flag": denied, "denial_reason_code": reason}


def _status(con):
    return dict(con.execute("SELECT check_id, status FROM dq_results").fetchall())


def test_demo_all_block_checks_pass(demo_con):
    df = demo_con.execute("SELECT * FROM dq_results").df()
    block = df[df.severity == "BLOCK"]
    assert len(block) >= 10
    assert (block.status == "PASS").all(), block[block.status != "PASS"]


def test_demo_planted_defects_quarantined(demo_con):
    q = dict(demo_con.execute("SELECT quarantine_reason, COUNT(*) FROM quarantine_encounters GROUP BY 1").fetchall())
    assert q == {"discharge_before_admit": 6}
    c = dict(demo_con.execute("SELECT quarantine_reason, COUNT(*) FROM quarantine_claims GROUP BY 1").fetchall())
    assert c["orphan_encounter"] == 4


def test_discharge_before_admit_is_quarantined_not_loaded(build_small):
    con = build_small(encounters=[enc("E1", "P001", "2024-03-05", "2024-03-01"), enc("E2", "P002", "2024-03-01", "2024-03-02")],
                      claims=[claim("C1", "E1"), claim("C2", "E2"), claim("C3", "E404")])
    assert [r[0] for r in con.execute("SELECT encounter_id FROM fact_encounter").fetchall()] == ["E2"]
    q = dict(con.execute("SELECT claim_id, quarantine_reason FROM quarantine_claims").fetchall())
    assert q == {"C1": "encounter_quarantined", "C3": "orphan_encounter"}
    s = _status(con)
    assert s["DQ01"] == "PASS" and s["DQ04"] == "PASS" and s["DQ14"] == "INFO"


def test_amount_rule_fails_gate(build_small):
    con = build_small(encounters=[enc("E1", "P001", "2024-03-01", "2024-03-02")],
                      claims=[claim("C1", "E1", billed=1000, allowed=500, paid=600)])
    assert _status(con)["DQ08"] == "FAIL"


def test_denial_without_reason_fails_gate(build_small):
    con = build_small(encounters=[enc("E1", "P001", "2024-03-01", "2024-03-02")],
                      claims=[claim("C1", "E1", paid=0, denied=1, reason=None)])
    assert _status(con)["DQ09"] == "FAIL"


def test_ed_timing_rule(build_small):
    ed = [{"ed_visit_id": "V1", "patient_id": "P001", "facility_id": "F01", "arrival_ts": "2024-03-01 10:00",
           "acuity_esi": 3, "door_to_provider_min": 50, "ed_los_min": 40, "ed_disposition": "DIS",
           "admitted_encounter_id": None, "payer_id": "P01"}]
    assert _status(build_small(ed_visits=ed))["DQ11"] == "FAIL"


def test_rls_entitlements_expand_all(demo_con):
    n = dict(demo_con.execute("SELECT username, COUNT(*) FROM dim_security_entitlement GROUP BY 1").fetchall())
    assert n["network_executive"] == 3 and n["f02_operations_mgr"] == 1
