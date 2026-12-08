# Executive Summary — Hospital Network Analytics on Tableau

*Reference architecture with working demo code on synthetic data (3 hospitals, 24 months, 2024–2025). No real
patient data; all identifiers are synthetic.*

## The problem

Capacity, quality and revenue-cycle numbers live in different systems (ADT/EHR, ED tracking, OR scheduling,
billing, survey vendor) and are reconciled by hand. Leaders cannot see, from one trusted source, whether beds will
run out next month, which units keep patients longer than expected, which discharged patients are likely to come
back, and which payers are holding cash. Every report also carries a privacy risk if small patient counts leak.

## The proposed solution

| Capability | What it delivers |
|---|---|
| One governed KPI layer | ALOS, LOS O/E, 30-day readmissions, census/occupancy, ED door-to-provider and LWBS, OR utilisation, denials, days in A/R, top-box — defined once in SQL |
| Privacy by design | PHI minimisation, synthetic patient keys, row-level security by facility/unit, small-cell suppression (n < 11) enforced in SQL, by a DQ gate and in Tableau |
| Quality gate | 15 checks (census reconciliation, orphan claims, suppression applied…); Tableau extracts refresh only when all BLOCK checks pass |
| Predictive | Readmission-risk model (logistic regression) and a daily census forecast with a back-test against simple baselines |
| Tableau Cloud delivery | Two certified published data sources, five dashboards, subscriptions and data-driven alerts |

**Technology:** cloud-neutral SQL warehouse (DuckDB locally), Python (pandas, scikit-learn), Tableau Cloud.

## What the demo shows (measured on synthetic data)

| Area | Result |
|---|---|
| 2025 KPIs | 13,652 discharges · ALOS 4.60 d · LOS O/E 1.107 · readmission 13.5 % · occupancy 77.0 % · initial denial rate 6.9 % · days in A/R 33.9 |
| Readmission model | AUC 0.757 on a time-based hold-out (5,263 index stays); top risk decile readmitted at 42.7 % = 3.25× the base rate |
| Census forecast | 28-day MAPE 6.30 % vs 7.13 % seasonal naive and 8.84 % same-day-last-year (6 monthly origins) |
| Signals recovered | Rising LOS in F02 Medicine (O/E 1.11 → 1.38); Commercial Plan B denials 16.5 % (55 % prior-auth); winter census +26.7 % over summer; ED crowding at F03 (LWBS 7.2 %) |
| Data quality | 11/11 BLOCK checks pass; 6 bad-date encounters and 4 orphan claims quarantined exactly as planted |
| Engineering | 34 pytest tests pass; full local build in ~2.3 s |

## Target outcomes for a real deployment (targets, not results)

| Outcome | How it would be measured |
|---|---|
| 0.2–0.4 day ALOS reduction in pilot units | LOS O/E vs 6-month pre-go-live baseline, same DRG mix |
| 1–2 point lower 30-day readmission rate in targeted cohorts | Readmission rate of outreach cohort vs matched non-outreach cohort |
| 20–30 % fewer prior-authorization denials for the worst payer | CO-197 denials per 1,000 claims vs baseline |
| 3–5 fewer days in A/R | Month-end days in A/R vs trailing-6-month baseline |
| No small-cell disclosures | Count of published cells 1–10 (DQ05) = 0 every run |

## Ask

A 10-week pilot at one facility: read-only extracts (ADT, ED, claims), a Dev warehouse schema, a Tableau Cloud
project, and named data owners for capacity, quality and revenue cycle. See `docs/roadmap.md`.

> Reference architecture built on synthetic data for portfolio purposes. No client or production data is included.
