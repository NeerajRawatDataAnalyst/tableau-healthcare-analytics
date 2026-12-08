"""Deterministic synthetic data generator for a 3-hospital network (seed 42).

No real patient data: every identifier is synthetic (P000001, E0000001, ...), facilities have generic
names, and there are no names, addresses, dates of birth or contact details. Ages are carried as a
birth year only (PHI minimisation).

Planted signals (ground truth in PLANTED, checked by run_local.py):
  1. Rising LOS in one unit (F02-MED): LOS multiplier grows linearly by ~30% over the 24 months.
  2. One payer with high initial denials (P04 Commercial Plan B), skewed to prior-authorization (CO-197).
  3. Winter census surge: respiratory / infection DRG groups peak in mid-January.
  4. ED crowding at one site (F03): longer door-to-provider times and more left-without-being-seen.
Planted defects (must be quarantined by sql/00_staging.sql):
  - 6 inpatient encounters with discharge_date < admit_date (dates swapped)
  - 4 orphan claims pointing at encounter ids that do not exist

Usage: python python/generate_data.py [--out sample-data]
"""
from __future__ import annotations

import argparse
import heapq
import math
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

SEED = 42
BURN_IN_START = date(2023, 11, 1)   # admissions generated from here so the census is complete on day 1
PERIOD_START = date(2024, 1, 1)
AS_OF = date(2025, 12, 31)

PLANTED = {
    "rising_los_unit": "F02-MED",
    "rising_los_total_drift": 0.30,
    "high_denial_payer": "P04",
    "high_denial_top_reason": "CO-197",
    "winter_peak_day_of_year": 20,
    "ed_crowding_facility": "F03",
    "bad_date_encounters": 6,
    "orphan_claims": 4,
}

FACILITIES = [  # id, name, setting, OR rooms, share of inpatient volume
    ("F01", "Hospital North (synthetic)", "Urban teaching", 4, 0.47),
    ("F02", "Hospital Central (synthetic)", "Urban community", 3, 0.35),
    ("F03", "Hospital South (synthetic)", "Rural community", 2, 0.18),
]
UNIT_NAMES = {"MED": "Medicine", "SURG": "General Surgery", "CARD": "Cardiology", "ORTH": "Orthopedics",
              "ICU": "Intensive Care", "ED": "Emergency Department", "OPS": "Outpatient Surgery",
              "OPC": "Outpatient Clinic & Infusion"}
STAFFED_BEDS = {
    "F01": {"MED": 52, "SURG": 16, "CARD": 16, "ORTH": 10, "ICU": 10},
    "F02": {"MED": 40, "SURG": 12, "CARD": 12, "ORTH": 8, "ICU": 8},
    "F03": {"MED": 26, "SURG": 8, "ICU": 6},
}
# id, description, unit, expected LOS (GMLOS-like), relative weight, share, seasonal amplitude, elective share, surgical
DRG = [
    ("G01", "Heart failure", "CARD", 4.2, 1.30, 0.09, 0.25, 0.0, 0),
    ("G02", "COPD exacerbation", "MED", 3.8, 1.00, 0.07, 0.60, 0.0, 0),
    ("G03", "Pneumonia & respiratory infection", "MED", 4.5, 1.20, 0.09, 0.90, 0.0, 0),
    ("G04", "Sepsis", "MED", 5.8, 1.90, 0.09, 0.35, 0.0, 0),
    ("G05", "Chest pain & acute MI", "CARD", 3.0, 1.60, 0.07, 0.10, 0.0, 0),
    ("G06", "Stroke", "MED", 4.6, 1.50, 0.05, 0.10, 0.0, 0),
    ("G07", "GI disorders & bleeding", "MED", 3.6, 1.00, 0.09, 0.00, 0.0, 0),
    ("G08", "Major joint replacement", "ORTH", 2.3, 2.00, 0.08, 0.00, 1.0, 1),
    ("G09", "Hip & femur fracture", "ORTH", 4.8, 2.10, 0.05, 0.15, 0.0, 1),
    ("G10", "Major bowel procedures", "SURG", 6.0, 2.60, 0.06, 0.00, 0.6, 1),
    ("G11", "Cholecystectomy & appendectomy", "SURG", 2.8, 1.40, 0.08, 0.00, 0.3, 1),
    ("G12", "Respiratory failure with ventilation", "ICU", 7.5, 3.20, 0.04, 0.90, 0.0, 0),
    ("G13", "Kidney & urinary tract infection", "MED", 3.5, 0.90, 0.08, 0.20, 0.0, 0),
    ("G14", "Cellulitis & skin infection", "MED", 3.4, 0.85, 0.06, 0.00, 0.0, 0),
]
OP_GROUPS = [("A01", "Ambulatory surgery", "OPS"), ("A02", "Ambulatory medical & infusion", "OPC")]
SEASONAL_SCALE = 0.5          # overall winter peak ~ +12% admissions
IP_ADMITS_PER_DAY = 35.0
PAYERS = [  # id, name, type, allowed ratio, initial denial rate, days to adjudicate
    ("P01", "Medicare", "Government", 0.30, 0.050, 16),
    ("P02", "Medicaid", "Government", 0.26, 0.080, 32),
    ("P03", "Commercial Plan A", "Commercial", 0.52, 0.055, 24),
    ("P04", "Commercial Plan B", "Commercial", 0.48, 0.170, 38),
    ("P05", "Commercial Plan C", "Commercial", 0.50, 0.060, 26),
    ("P06", "Self-pay", "Self-pay", 0.35, 0.000, 75),
]
DENIAL_REASONS = [  # CARC-style codes (public standard code set)
    ("CO-16", "Missing or incomplete information", "Front end / registration"),
    ("CO-197", "Precertification / prior authorization absent", "Access / authorization"),
    ("CO-50", "Not deemed medically necessary", "Clinical documentation"),
    ("CO-11", "Diagnosis inconsistent with procedure", "Coding"),
    ("CO-29", "Timely filing limit expired", "Billing"),
    ("CO-18", "Duplicate claim", "Billing"),
    ("CO-27", "Coverage terminated before service", "Eligibility"),
]
DENIAL_MIX_BASE = [0.28, 0.18, 0.17, 0.15, 0.07, 0.08, 0.07]
DENIAL_MIX_P04 = [0.12, 0.55, 0.15, 0.08, 0.03, 0.04, 0.03]
ED_TREAT_RELEASE_PER_DAY = {"F01": 26.0, "F02": 19.0, "F03": 13.0}
ED_D2P_MEDIAN = {"F01": 20.0, "F02": 24.0, "F03": 36.0}
OP_PER_WEEKDAY = {"F01": (9.0, 8.0), "F02": (6.0, 5.0), "F03": (4.0, 4.0)}
LOS_FACILITY_FACTOR = {"F01": 1.00, "F02": 1.02, "F03": 0.97}
N_PATIENTS = 32000


def winter(d: date) -> float:
    """+1 at the winter peak (mid/late January), -1 in mid-summer."""
    return math.cos(2 * math.pi * (d.timetuple().tm_yday - PLANTED["winter_peak_day_of_year"]) / 365.25)


def period_fraction(d: date) -> float:
    return min(max((d - PERIOD_START).days / (AS_OF - PERIOD_START).days, 0.0), 1.0)


def daterange(a: date, b: date):
    for i in range((b - a).days + 1):
        yield a + timedelta(days=i)


def unit_for(fac: str, unit: str) -> str:
    if unit in STAFFED_BEDS[fac]:
        return f"{fac}-{unit}"
    return f"{fac}-{'SURG' if unit == 'ORTH' else 'MED'}"


def build_reference(rng):
    facilities = pd.DataFrame([(f, n, s, r, sum(STAFFED_BEDS[f].values())) for f, n, s, r, _ in FACILITIES],
                              columns=["facility_id", "facility_name", "setting", "or_rooms", "staffed_beds"])
    depts = []
    for f, *_ in FACILITIES:
        for u, b in STAFFED_BEDS[f].items():
            depts.append((f"{f}-{u}", f, u, UNIT_NAMES[u], b, 1))
        for u in ("ED", "OPS", "OPC"):
            depts.append((f"{f}-{u}", f, u, UNIT_NAMES[u], 0, 0))
    departments = pd.DataFrame(depts, columns=["dept_id", "facility_id", "unit_code", "unit_name", "staffed_beds",
                                               "is_inpatient_unit"])
    payers = pd.DataFrame([(p[0], p[1], p[2]) for p in PAYERS], columns=["payer_id", "payer_name", "payer_type"])
    groups = [(g[0], g[1], "Inpatient", g[3], g[4], g[8]) for g in DRG]
    groups += [(a, d, "Outpatient", 0.0, 0.0, int(a == "A01")) for a, d, _ in OP_GROUPS]
    dx = pd.DataFrame(groups, columns=["drg_group_id", "drg_group_name", "setting", "expected_los_days",
                                       "relative_weight", "is_surgical"])
    prov, i = [], 1
    for _, r in departments.iterrows():
        k = 3 if r.unit_code in ("ICU", "OPS", "OPC") else 5 if r.unit_code != "MED" else 8
        for _ in range(k):
            prov.append((f"PR{i:03d}", r.facility_id, r.dept_id, r.unit_name,
                         rng.choice(["Physician", "Physician", "Physician", "Advanced practice provider"])))
            i += 1
    providers = pd.DataFrame(prov, columns=["provider_id", "facility_id", "dept_id", "specialty", "provider_type"])
    reasons = pd.DataFrame(DENIAL_REASONS, columns=["denial_reason_code", "denial_reason", "denial_category"])
    ent = pd.DataFrame([
        ("network_executive", "ALL", "Executive"), ("rcm_analyst", "ALL", "Revenue cycle"),
        ("quality_analyst", "ALL", "Quality"), ("f01_operations_mgr", "F01", "Facility manager"),
        ("f02_operations_mgr", "F02", "Facility manager"), ("f03_operations_mgr", "F03", "Facility manager"),
    ], columns=["username", "facility_id", "role"])
    return facilities, departments, payers, dx, providers, reasons, ent


def build_patients(rng):
    frailty = rng.gamma(0.8, 1.25, N_PATIENTS)
    age_2025 = np.clip(rng.normal(56 + 9 * np.minimum(frailty, 2.5), 15), 18, 98).round().astype(int)
    chronic = np.clip(rng.poisson(0.6 + 1.1 * frailty), 0, 8)
    sex = rng.choice(["F", "M"], N_PATIENTS)
    home = rng.choice(["F01", "F02", "F03"], N_PATIENTS, p=[0.47, 0.35, 0.18])
    payer = np.empty(N_PATIENTS, dtype=object)
    old = age_2025 >= 65
    payer[old] = rng.choice(["P01", "P02", "P03", "P04", "P05"], old.sum(), p=[0.82, 0.03, 0.06, 0.06, 0.03])
    payer[~old] = rng.choice(["P02", "P03", "P04", "P05", "P06"], (~old).sum(), p=[0.25, 0.30, 0.22, 0.15, 0.08])
    return pd.DataFrame({"patient_id": [f"P{i + 1:06d}" for i in range(N_PATIENTS)], "birth_year": 2025 - age_2025,
                         "sex": sex, "chronic_conditions": chronic, "home_facility_id": home, "payer_id": payer,
                         "_frailty": frailty})


def generate(out_dir: Path) -> dict:
    rng = np.random.default_rng(SEED)
    facilities, departments, payers, dx, providers, reasons, ent = build_reference(rng)
    patients = build_patients(rng)
    drg = {g[0]: g for g in DRG}
    prov_by_dept = providers.groupby("dept_id")["provider_id"].apply(list).to_dict()
    pat_idx_by_fac = {f: np.where(patients.home_facility_id.values == f)[0] for f, *_ in FACILITIES}
    frail = patients["_frailty"].values
    w_by_fac = {f: (frail[ix] + 0.15) / (frail[ix] + 0.15).sum() for f, ix in pat_idx_by_fac.items()}
    pat_age_base = (2025 - patients.birth_year.values)
    pat_chronic = patients.chronic_conditions.values
    pat_payer = patients.payer_id.values

    # ---- 1. primary (non-readmission) inpatient admissions ----
    primaries = []  # (date, facility, drg_id, source)
    for d in daterange(BURN_IN_START, AS_OF):
        wk = d.weekday() < 5
        wt = winter(d)
        for f, _, _, _, share in FACILITIES:
            for g in DRG:
                gid, _, unit, _, _, gshare, seas, elect, _ = g
                if f == "F03" and gid == "G08":
                    continue
                base = IP_ADMITS_PER_DAY * share * gshare * (1 + SEASONAL_SCALE * seas * wt)
                lam_e = base * elect * (7 / 5 if wk else 0.0)
                lam_u = base * (1 - elect) * (1.04 if wk else 0.90)
                for _ in range(rng.poisson(lam_e)):
                    primaries.append((d, f, gid, "ELECTIVE"))
                for _ in range(rng.poisson(lam_u)):
                    primaries.append((d, f, gid, "ED" if rng.random() < 0.82 else "REFERRAL"))
    # vectorised patient draw per facility (frailer patients are admitted more often)
    by_fac = {}
    for k, (_, f, _, _) in enumerate(primaries):
        by_fac.setdefault(f, []).append(k)
    pat_of = np.empty(len(primaries), dtype=int)
    for f, ks in by_fac.items():
        pat_of[ks] = rng.choice(pat_idx_by_fac[f], size=len(ks), p=w_by_fac[f])
    heap = [(d, k, f, gid, src, int(pat_of[k])) for k, (d, f, gid, src) in enumerate(primaries)]
    heapq.heapify(heap)
    seq = len(primaries)

    history: dict[int, list[date]] = {}
    ip_rows = []
    emergency_ids = [g[0] for g in DRG if g[7] < 1.0]
    while heap:
        d, _, f, gid, src, p = heapq.heappop(heap)
        if d > AS_OF:
            continue
        g = drg[gid]
        unit = g[2]
        dept = unit_for(f, unit)
        if gid == "G04" and rng.random() < 0.2:
            dept = unit_for(f, "ICU")
        age = int(pat_age_base[p] - (2025 - d.year))
        mult = LOS_FACILITY_FACTOR[f] * (1.10 if age >= 80 else 1.0)
        if dept == PLANTED["rising_los_unit"]:
            mult *= 1 + PLANTED["rising_los_total_drift"] * period_fraction(d)
        los = max(1, int(round(g[3] * mult * rng.lognormal(-0.06, 0.42))))
        disc = d + timedelta(days=los)
        prior = sum(1 for x in history.get(p, []) if (d - x).days <= 365)
        history.setdefault(p, []).append(d)
        # disposition
        p_exp = 0.10 if gid == "G12" else 0.06 if gid == "G04" else 0.012
        p_snf = 0.35 if gid in ("G09", "G06") else (0.18 if age >= 75 else 0.05)
        p_hha = 0.20 if age >= 65 else 0.08
        p_ama = 0.03 if age < 50 else 0.008
        r = rng.random()
        disp = ("EXP" if r < p_exp else "SNF" if r < p_exp + p_snf else "HHA" if r < p_exp + p_snf + p_hha
                else "AMA" if r < p_exp + p_snf + p_hha + p_ama else "TRA" if r < p_exp + p_snf + p_hha + p_ama + 0.015
                else "HOME")
        payer = pat_payer[p]
        ip_rows.append([d, disc, p, f, dept, gid, payer, src, disp, age, los])
        if disp == "EXP":
            continue
        # unplanned 30-day readmission
        logit = (-4.35 + 0.28 * pat_chronic[p] + 0.35 * min(prior, 4) + 0.012 * (age - 65)
                 + 0.55 * (gid in ("G01", "G02")) + 0.25 * (gid in ("G04", "G12")) - 0.6 * (src == "ELECTIVE")
                 + 0.35 * (disp == "HOME" and age >= 75) + 0.30 * (payer == "P02") + 0.40 * (disp == "AMA")
                 + 0.15 * (los > 7))
        if rng.random() < 1 / (1 + math.exp(-logit)):
            gap = int(min(30, 1 + rng.gamma(1.3, 7.0)))
            rf = f if rng.random() < 0.85 else str(rng.choice(["F01", "F02", "F03"]))
            rg = gid if rng.random() < 0.5 else str(rng.choice(emergency_ids))
            if rf == "F03" and rg == "G08":
                rg = "G09"
            heapq.heappush(heap, (disc + timedelta(days=gap), seq, rf, rg, "ED" if rng.random() < 0.85 else "REFERRAL", p))
            seq += 1
        # planned staged procedure (must NOT count as a readmission)
        if gid == "G10" and rng.random() < 0.06:
            heapq.heappush(heap, (disc + timedelta(days=int(rng.integers(14, 29))), seq, f, "G11", "ELECTIVE", p))
            seq += 1

    ip = pd.DataFrame(ip_rows, columns=["admit_date", "discharge_date", "p", "facility_id", "dept_id", "drg_group_id",
                                        "payer_id", "admit_source", "discharge_disposition", "age", "los"])
    ip.loc[ip.discharge_date > AS_OF, ["discharge_date", "discharge_disposition"]] = None  # still in house
    ip = ip[(ip.discharge_date.isna()) | (ip.discharge_date >= PERIOD_START)].sort_values(["admit_date", "facility_id"])
    ip = ip.reset_index(drop=True)
    ip["encounter_type"] = "IP"

    # ---- 2. outpatient encounters ----
    op_rows = []
    for d in daterange(PERIOD_START, AS_OF):
        if d.weekday() >= 5:
            continue
        for f, (n_s, n_m) in OP_PER_WEEKDAY.items():
            for gid, lam in (("A01", n_s), ("A02", n_m)):
                for _ in range(rng.poisson(lam)):
                    p = int(rng.choice(pat_idx_by_fac[f]))
                    op_rows.append([d, d, p, f, f"{f}-{'OPS' if gid == 'A01' else 'OPC'}", gid, pat_payer[p], "SCHEDULED",
                                    "HOME", int(pat_age_base[p] - (2025 - d.year)), 0])
    op = pd.DataFrame(op_rows, columns=ip.columns[:-1])
    op["encounter_type"] = "OP"
    enc = pd.concat([ip, op], ignore_index=True).sort_values(["admit_date", "encounter_type", "facility_id"],
                                                             kind="stable").reset_index(drop=True)
    enc["encounter_id"] = [f"E{i + 1:07d}" for i in range(len(enc))]
    enc["patient_id"] = patients.patient_id.values[enc.p.values]
    enc["attending_provider_id"] = [str(rng.choice(prov_by_dept[x])) for x in enc.dept_id]

    # ---- 3. ED visits (treat-and-release + those admitted) ----
    def ed_visit(d, f, p, admitted_eid=None):
        hour = int(rng.choice(24, p=ED_HOUR_P))
        ts = datetime(d.year, d.month, d.day, hour, int(rng.integers(0, 60)))
        esi = int(rng.choice([1, 2, 3, 4, 5], p=[0.02, 0.30, 0.55, 0.12, 0.01] if admitted_eid else
                             [0.005, 0.08, 0.42, 0.37, 0.125]))
        fac_esi = {1: 0.1, 2: 0.5, 3: 1.0, 4: 1.2, 5: 1.3}[esi]
        evening = 1.35 if 15 <= hour <= 23 else 1.0
        d2p = ED_D2P_MEDIAN[f] * fac_esi * evening * (1 + 0.25 * max(winter(d), 0)) * rng.lognormal(0, 0.6)
        d2p = max(1, int(round(d2p)))
        if admitted_eid:
            return [ts, esi, d2p, d2p + int(rng.lognormal(math.log(300), 0.45)), "ADM", admitted_eid]
        if esi >= 3 and rng.random() < 1 / (1 + math.exp(-(d2p - 118) / 16)):
            return [ts, esi, None, max(5, int(d2p * rng.uniform(0.4, 0.9))), "LWBS", None]
        disp = "TRF" if rng.random() < 0.012 else "DIS"
        return [ts, esi, d2p, d2p + int(rng.lognormal(math.log(130), 0.5)), disp, None]

    ed_rows = []
    adm = enc[(enc.encounter_type == "IP") & (enc.admit_source == "ED") & (enc.admit_date >= PERIOD_START)]
    for r in adm.itertuples():
        ed_rows.append([r.facility_id, r.p] + ed_visit(r.admit_date, r.facility_id, r.p, r.encounter_id))
    ed_pool_w = (frail + 0.5) / (frail + 0.5).sum()
    for d in daterange(PERIOD_START, AS_OF):
        dow = 1.10 if d.weekday() == 0 else 0.97
        for f, lam in ED_TREAT_RELEASE_PER_DAY.items():
            n = rng.poisson(lam * dow * (1 + 0.10 * winter(d)))
            ps = rng.choice(N_PATIENTS, size=n, p=ed_pool_w)
            for p in ps:
                ed_rows.append([f, int(p)] + ed_visit(d, f, int(p)))
    ed = pd.DataFrame(ed_rows, columns=["facility_id", "p", "arrival_ts", "acuity_esi", "door_to_provider_min",
                                        "ed_los_min", "ed_disposition", "admitted_encounter_id"])
    ed = ed.sort_values(["arrival_ts", "facility_id"], kind="stable").reset_index(drop=True)
    ed.insert(0, "ed_visit_id", [f"V{i + 1:07d}" for i in range(len(ed))])
    ed.insert(1, "patient_id", patients.patient_id.values[ed.p.values])
    ed["payer_id"] = pat_payer[ed.p.values]
    ed["arrival_ts"] = ed.arrival_ts.dt.strftime("%Y-%m-%d %H:%M")
    ed["door_to_provider_min"] = ed.door_to_provider_min.astype("Int64")

    # ---- 4. OR cases ----
    or_median = {"G08": 140, "G09": 125, "G10": 210, "G11": 95, "A01": 85}
    rooms = {f: r for f, _, _, r, _ in FACILITIES}
    or_rows = []
    for r in enc[enc.drg_group_id.isin(list(or_median))].itertuples():
        cd = r.admit_date if r.admit_source in ("ELECTIVE", "SCHEDULED") else r.admit_date + timedelta(days=1)
        if cd < PERIOD_START or cd > AS_OF:
            continue
        mins = int(rng.lognormal(math.log(or_median[r.drg_group_id]), 0.3))
        or_rows.append([r.encounter_id, r.facility_id, f"{r.facility_id}-OR{int(rng.integers(1, rooms[r.facility_id] + 1))}",
                        cd, r.drg_group_id, int(round(mins * rng.uniform(0.85, 1.10))), mins,
                        int(rng.exponential(9))])
    orc = pd.DataFrame(or_rows, columns=["encounter_id", "facility_id", "room_id", "case_date", "procedure_group_id",
                                         "scheduled_minutes", "in_room_minutes", "start_delay_min"])
    orc = orc.sort_values(["case_date", "room_id"], kind="stable").reset_index(drop=True)
    orc.insert(0, "or_case_id", [f"S{i + 1:06d}" for i in range(len(orc))])

    # ---- 5. claims (IP + OP; ED charges for admitted patients roll into the IP claim) ----
    pay = {p[0]: p for p in PAYERS}
    rcodes = [x[0] for x in DENIAL_REASONS]
    cl_rows = []
    gw = dict(zip(dx.drg_group_id, dx.relative_weight))
    gl = dict(zip(dx.drg_group_id, dx.expected_los_days))
    for r in enc[enc.discharge_date.notna()].itertuples():
        submit = r.discharge_date + timedelta(days=3 + int(rng.poisson(3)))
        if submit > AS_OF:
            continue  # discharged, not final billed (DNFB) at the as-of date
        if r.encounter_type == "IP":
            billed = gw[r.drg_group_id] * 9500 * (0.6 + 0.4 * r.los / gl[r.drg_group_id]) * rng.lognormal(0, 0.15)
        else:
            billed = (6500 if r.drg_group_id == "A01" else 1400) * rng.lognormal(0, 0.35)
        _, _, ptype, ratio, den, days = pay[r.payer_id]
        allowed = billed * ratio * rng.uniform(0.95, 1.05)
        adj = submit + timedelta(days=int(days + rng.poisson(4)))
        denied = rng.random() < den
        reason = str(rng.choice(rcodes, p=DENIAL_MIX_P04 if r.payer_id == "P04" else DENIAL_MIX_BASE)) if denied else None
        if denied:
            overturned = rng.random() < 0.55
            close = adj + timedelta(days=int(rng.integers(30, 61)) if overturned else 45)
            paid = allowed * 0.95 if overturned else 0.0
        else:
            close = adj
            paid = allowed * (rng.uniform(0.40, 0.55) if ptype == "Self-pay" else rng.uniform(0.90, 1.0))
        if adj > AS_OF:
            status, adj_s, close_s, paid, init, reason = "PENDING", None, None, 0.0, 0, None
        elif close > AS_OF:
            status, adj_s, close_s, paid, init = ("IN_APPEAL" if denied else "PAID"), adj, None, 0.0, int(denied)
        else:
            status, adj_s, close_s, init = ("DENIED" if denied and paid == 0 else "PAID"), adj, close, int(denied)
        cl_rows.append([r.encounter_id, r.payer_id, submit, adj_s, close_s, round(billed), round(allowed),
                        round(paid), status, init, reason])
    cl = pd.DataFrame(cl_rows, columns=["encounter_id", "payer_id", "submit_date", "adjudication_date", "closed_date",
                                        "billed_amount", "allowed_amount", "paid_amount", "claim_status",
                                        "initial_denial_flag", "denial_reason_code"])
    # planted orphan claims
    orphans = cl.sample(PLANTED["orphan_claims"], random_state=SEED).copy()
    orphans["encounter_id"] = [f"E99999{i:02d}" for i in range(1, PLANTED["orphan_claims"] + 1)]
    cl = pd.concat([cl, orphans], ignore_index=True).sort_values("submit_date", kind="stable").reset_index(drop=True)
    cl.insert(0, "claim_id", [f"C{i + 1:07d}" for i in range(len(cl))])

    # ---- 6. patient experience surveys ----
    sv_rows = []
    for r in enc[(enc.encounter_type == "IP") & enc.discharge_disposition.isin(["HOME", "HHA"])].itertuples():
        if rng.random() > 0.27:
            continue
        rd = r.discharge_date + timedelta(days=int(rng.integers(5, 36)))
        if rd > AS_OF:
            continue
        oe = r.los / gl[r.drg_group_id]
        s = 9.1 - 0.9 * (oe > 1.5) - 0.5 * (r.facility_id == "F03") + rng.normal(0, 1.3)
        sv_rows.append([r.encounter_id, rd, int(np.clip(round(s), 0, 10)), int(rng.random() < 0.55 + 0.04 * s)])
    sv = pd.DataFrame(sv_rows, columns=["encounter_id", "response_date", "overall_rating_0_10", "would_recommend"])
    sv.insert(0, "survey_id", [f"Q{i + 1:06d}" for i in range(len(sv))])

    # ---- 7. planted date defects, then write ----
    bad = enc[(enc.encounter_type == "IP") & enc.discharge_date.notna() & (enc.los >= 3)
              & (enc.admit_date >= date(2025, 1, 1))].sample(PLANTED["bad_date_encounters"], random_state=SEED).index
    enc.loc[bad, ["admit_date", "discharge_date"]] = enc.loc[bad, ["discharge_date", "admit_date"]].values

    enc_out = enc[["encounter_id", "patient_id", "facility_id", "dept_id", "encounter_type", "admit_date",
                   "discharge_date", "drg_group_id", "payer_id", "attending_provider_id", "admit_source",
                   "discharge_disposition"]]
    ed_out = ed[["ed_visit_id", "patient_id", "facility_id", "arrival_ts", "acuity_esi", "door_to_provider_min",
                 "ed_los_min", "ed_disposition", "admitted_encounter_id", "payer_id"]]
    pat_out = patients[["patient_id", "birth_year", "sex", "chronic_conditions", "home_facility_id"]]
    out_dir.mkdir(parents=True, exist_ok=True)
    files = {
        "facilities": facilities, "departments": departments, "payers": payers, "diagnosis_groups": dx,
        "providers": providers, "denial_reasons": reasons, "security_entitlements": ent, "patients": pat_out,
        "encounters": enc_out, "ed_visits": ed_out, "claims": cl, "or_cases": orc, "surveys": sv,
    }
    counts = {}
    for name, df in files.items():
        df.to_csv(out_dir / f"{name}.csv", index=False, lineterminator="\n")
        counts[name] = len(df)
    return counts


_h = np.array([2, 1.5, 1.2, 1, 1, 1.3, 2, 3, 4.5, 5.5, 6, 6, 6, 5.8, 5.6, 5.6, 5.5, 5.4, 5.2, 4.8, 4.2, 3.6, 3, 2.4])
ED_HOUR_P = _h / _h.sum()

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "sample-data"))
    a = ap.parse_args()
    for k, v in generate(Path(a.out)).items():
        print(f"{k:24s}{v:>9,d}")
