"""Shared fixtures: the full demo database (built once) and a tiny hand-made dataset factory."""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pipeline  # noqa: E402

ENC_COLS = ["encounter_id", "patient_id", "facility_id", "dept_id", "encounter_type", "admit_date", "discharge_date",
            "drg_group_id", "payer_id", "attending_provider_id", "admit_source", "discharge_disposition"]
CLAIM_COLS = ["claim_id", "encounter_id", "payer_id", "submit_date", "adjudication_date", "closed_date", "billed_amount",
              "allowed_amount", "paid_amount", "claim_status", "initial_denial_flag", "denial_reason_code"]
ED_COLS = ["ed_visit_id", "patient_id", "facility_id", "arrival_ts", "acuity_esi", "door_to_provider_min", "ed_los_min",
           "ed_disposition", "admitted_encounter_id", "payer_id"]


@pytest.fixture(scope="session")
def demo_con():
    """Full pipeline over the committed sample-data (requires generate_data.py to have been run)."""
    con = pipeline.build()
    yield con
    con.close()


def enc(eid, pid, admit, disch, *, dept="F01-MED", drg="G01", source="ED", disp="HOME", etype="IP", payer="P01"):
    return {"encounter_id": eid, "patient_id": pid, "facility_id": dept[:3], "dept_id": dept, "encounter_type": etype,
            "admit_date": admit, "discharge_date": disch, "drg_group_id": drg, "payer_id": payer,
            "attending_provider_id": "PR001", "admit_source": source,
            "discharge_disposition": disp if disch else None}


def make_frames(encounters=(), claims=(), ed_visits=(), patients=None):
    pats = patients or [{"patient_id": f"P{i:03d}", "birth_year": 1950, "sex": "F", "chronic_conditions": 2,
                         "home_facility_id": "F01"} for i in range(1, 60)]
    return {
        "facilities": pd.DataFrame([{"facility_id": "F01", "facility_name": "Test Hospital", "setting": "Test",
                                     "or_rooms": 1, "staffed_beds": 20}]),
        "departments": pd.DataFrame([
            {"dept_id": "F01-MED", "facility_id": "F01", "unit_code": "MED", "unit_name": "Medicine", "staffed_beds": 10, "is_inpatient_unit": 1},
            {"dept_id": "F01-SURG", "facility_id": "F01", "unit_code": "SURG", "unit_name": "General Surgery", "staffed_beds": 10, "is_inpatient_unit": 1},
            {"dept_id": "F01-ED", "facility_id": "F01", "unit_code": "ED", "unit_name": "Emergency Department", "staffed_beds": 0, "is_inpatient_unit": 0},
            {"dept_id": "F01-OPC", "facility_id": "F01", "unit_code": "OPC", "unit_name": "Outpatient Clinic", "staffed_beds": 0, "is_inpatient_unit": 0},
        ]),
        "payers": pd.DataFrame([{"payer_id": "P01", "payer_name": "Medicare", "payer_type": "Government"},
                                {"payer_id": "P04", "payer_name": "Commercial Plan B", "payer_type": "Commercial"}]),
        "diagnosis_groups": pd.DataFrame([
            {"drg_group_id": "G01", "drg_group_name": "Heart failure", "setting": "Inpatient", "expected_los_days": 4.0, "relative_weight": 1.3, "is_surgical": 0},
            {"drg_group_id": "G08", "drg_group_name": "Major joint replacement", "setting": "Inpatient", "expected_los_days": 2.0, "relative_weight": 2.0, "is_surgical": 1},
            {"drg_group_id": "A02", "drg_group_name": "Ambulatory medical", "setting": "Outpatient", "expected_los_days": 0.0, "relative_weight": 0.0, "is_surgical": 0},
        ]),
        "providers": pd.DataFrame([{"provider_id": "PR001", "facility_id": "F01", "dept_id": "F01-MED", "specialty": "Medicine", "provider_type": "Physician"}]),
        "denial_reasons": pd.DataFrame([{"denial_reason_code": "CO-197", "denial_reason": "Prior authorization absent", "denial_category": "Access"}]),
        "security_entitlements": pd.DataFrame([{"username": "f01_operations_mgr", "facility_id": "F01", "role": "Facility manager"}]),
        "patients": pd.DataFrame(pats),
        "encounters": pd.DataFrame(list(encounters), columns=ENC_COLS),
        "ed_visits": pd.DataFrame(list(ed_visits), columns=ED_COLS),
        "claims": pd.DataFrame(list(claims), columns=CLAIM_COLS),
        "or_cases": pd.DataFrame(columns=["or_case_id", "encounter_id", "facility_id", "room_id", "case_date", "procedure_group_id",
                                          "scheduled_minutes", "in_room_minutes", "start_delay_min"]),
        "surveys": pd.DataFrame(columns=["survey_id", "encounter_id", "response_date", "overall_rating_0_10", "would_recommend"]),
    }


@pytest.fixture
def build_small():
    cons = []

    def _build(*, as_of=date(2024, 12, 31), period_start=date(2024, 1, 1), **kw):
        con = pipeline.build(frames=make_frames(**kw), as_of=as_of, period_start=period_start)
        cons.append(con)
        return con

    yield _build
    for c in cons:
        c.close()
