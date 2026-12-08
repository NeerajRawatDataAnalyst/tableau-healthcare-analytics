# Data Governance

## Ownership

| Domain | Data owner (role) | Steward (role) | Certified objects |
|---|---|---|---|
| Encounters, census, LOS | VP Patient Flow | Capacity analyst | `fact_encounter`, `fact_bed_day`, `vw_los_monthly`, `vw_census_*` |
| Readmissions | CMO / Quality | Quality analyst | `vw_readmission_index`, `rpt_readmission_*` |
| ED and OR | ED / Perioperative directors | Operations analyst | `fact_ed_visit`, `fact_or_case`, `vw_ed_monthly`, `vw_or_utilization_monthly` |
| Revenue cycle | CFO / Revenue-cycle director | RCM analyst | `fact_claim`, `vw_claims_payer_monthly`, `vw_denial_reasons`, `vw_ar_days` |
| Patient experience | Patient Experience lead | Quality analyst | `fact_survey`, `rpt_satisfaction_unit_month` |
| Security entitlements | Privacy officer | BI administrator | `dim_security_entitlement` |

## KPI dictionary (single definition, implemented once in SQL)

| KPI | Definition | Grain rule |
|---|---|---|
| ALOS | Σ LOS midnights ÷ Σ inpatient discharges (by discharge date) | ratio of sums |
| LOS O/E | Σ actual LOS ÷ Σ expected LOS of the DRG group | ratio of sums |
| 30-day readmission rate | Unplanned IP admission within 0–30 days of an eligible index discharge ÷ eligible index discharges | index rules in `vw_readmission_index` |
| Midnight census / occupancy | Patients in a bed at midnight ÷ staffed beds | unit-day |
| Door-to-provider | Minutes from arrival to first provider contact; median | ED visit; LWBS excluded |
| LWBS rate | ED visits that left before provider contact ÷ ED arrivals | ED visit |
| OR utilisation | Weekday in-room minutes ÷ (rooms × 600 min × weekdays) | facility-month |
| Initial denial rate | Claims denied at first adjudication ÷ adjudicated claims | by submit month |
| Days in A/R | Open A/R (allowed) ÷ average daily allowed of the trailing 90 days | as-of date |
| Net collection rate | Paid ÷ allowed on closed claims | claim |
| Top-box % | Responses rating 9–10 ÷ responses | survey |

Readmission index rules (eligible index = discharged alive, not AMA, not transferred to another acute hospital,
discharge ≥ 30 days before as-of; planned/elective readmissions excluded) are documented in the SQL header and
pinned by `python/tests/test_readmission.py`.

## Change control

- KPI logic changes = pull request touching `sql/` plus the test that pins the rule; owner approval required.
- Published data sources carry the Tableau "Certified" badge only after the checklist in
  [`../tableau/data_source.md`](../tableau/data_source.md); description field states owner and refresh.
- Tableau Catalog / lineage shows which workbooks use each certified field; deprecations announced one cycle ahead.

## Data classification

| Class | Examples | Handling |
|---|---|---|
| PHI-minimised row level | `fact_*`, `dim_patient` | Restricted source, RLS, audit |
| Aggregated, suppressed | `rpt_*` | Broad internal distribution |
| Reference | `dim_diagnosis_group`, `dim_payer` | Open internally |
| Security | `dim_security_entitlement` | Privacy officer approval for changes |
