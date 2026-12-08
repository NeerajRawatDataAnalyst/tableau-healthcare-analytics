# Data Quality

Two mechanisms: **quarantine** in staging (bad rows never reach the star schema) and a **gate** after the KPI
layer (`sql/04_dq_checks.sql` → `dq_results`). Severity BLOCK stops the Tableau extract refresh; WARN publishes
with a flag; INFO reports counts.

## Quarantine rules (`sql/00_staging.sql`)

| Object | Rule | Reason code |
|---|---|---|
| `quarantine_encounters` | admit date missing, or discharge date earlier than admit date | `missing_admit_date`, `discharge_before_admit` |
| `quarantine_claims` | claim's encounter does not exist / was quarantined | `orphan_encounter`, `encounter_quarantined` |

The generator plants 6 encounters with swapped dates and 4 orphan claims; the demo run quarantines exactly those
(plus the 6 claims that belong to the quarantined encounters).

## Gate checks (`dq_results`)

| ID | Check | Severity | Demo result |
|---|---|---|---|
| DQ01 | discharge ≥ admit in `fact_encounter` | BLOCK | PASS |
| DQ02 | census reconciliation: rows in `fact_bed_day` = Σ inpatient midnights | BLOCK | PASS |
| DQ03 | census reconciliation: `vw_census_daily` total = bed-days in the reporting period | BLOCK | PASS |
| DQ04 | no orphan claims in `fact_claim` | BLOCK | PASS |
| DQ05 | suppression applied: no count 1–10 in any `rpt_*` view | BLOCK | PASS |
| DQ06 | suppressed rows carry no rate | BLOCK | PASS |
| DQ07 | `encounter_id` unique | BLOCK | PASS |
| DQ08 | 0 ≤ paid ≤ allowed ≤ billed | BLOCK | PASS |
| DQ09 | initially denied claims have a denial reason | BLOCK | PASS |
| DQ10 | inpatient encounters reference a valid DRG group and inpatient unit | BLOCK | PASS |
| DQ11 | ED timing: LWBS has no provider time; seen patients 0 ≤ door-to-provider ≤ ED LOS | BLOCK | PASS |
| DQ12 | admitted ED visits link to an inpatient encounter | WARN | 4 (their IP encounters were quarantined) |
| DQ13 | unit-days above 110 % of staffed beds | WARN | 761 unit-days (surge, mostly F02-MED in winter) |
| DQ14 | raw encounters quarantined | INFO | 6 |
| DQ15 | raw claims quarantined | INFO | 10 |

## Tests that prove the gate works

`python/tests/test_dq.py` builds tiny hand-made datasets and asserts that a bad amount (DQ08), a denial without a
reason (DQ09) and impossible ED timings (DQ11) turn the gate to FAIL, and that bad-date encounters and orphan claims
are quarantined with the right reason. `test_suppression.py` pins the n < 11 boundary (10 suppressed, 11 shown).

## Validation against source (production design)

- Daily control totals from the source extract (row counts, Σ billed) compared with `raw_*` before staging.
- Midnight census compared with the ADT system's own census report for one unit per day (sampled).
- Monthly reconciliation of paid amounts with 835 remittance totals.
