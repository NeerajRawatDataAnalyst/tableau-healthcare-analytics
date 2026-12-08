# Published Data Sources — Design

Two certified published data sources on Tableau Cloud, both built on the warehouse star schema
(`sql/01_dimensions.sql`, `sql/02_facts.sql`, `sql/03_kpi_views.sql`). Status: design spec — the `.tdsx` files
are not committed.

| Data source | Audience | Content | Row-level PHI-minimised data? |
|---|---|---|---|
| `hc_operations` | Quality, capacity and revenue-cycle analysts (named group) | Facts + dimensions + `vw_*` views | Yes (synthetic patient key, birth year, no direct identifiers) |
| `hc_quality_published` | Executives, managers, subscriptions | `rpt_*` suppressed aggregates + `vw_kpi_network_monthly`, `vw_census_*`, `vw_ed_monthly`, `vw_or_utilization_monthly`, `vw_claims_payer_monthly`, `vw_ar_days` | No — aggregates only, cells 1–10 suppressed |

## `hc_operations` — logical model (multi-fact relationships)

Tableau relationships (not joins) so each fact keeps its own grain; shared dimensions use the multi-fact
relationship model (Tableau 2024.2+).

```mermaid
flowchart LR
    DD["dim_date"] --- FE["fact_encounter (encounter)"]
    DD --- FB["fact_bed_day (encounter x midnight)"]
    DD --- FV["fact_ed_visit (ED arrival)"]
    DD --- FC["fact_claim (claim)"]
    DF["dim_facility"] --- FE
    DF --- FB
    DF --- FV
    DF --- FC
    DF --- SE["dim_security_entitlement"]
    DP["dim_payer"] --- FE
    DP --- FC
    DG["dim_diagnosis_group"] --- FE
    DE["dim_department"] --- FE
    DE --- FB
    FE --- RI["vw_readmission_index (index stay)"]
```

| Relationship | Fields | Cardinality / integrity setting |
|---|---|---|
| fact_* → dim_date | `admit_date_key` / `census_date_key` / `arrival_date_key` / submit date → `date_key` | many-to-one, all records match |
| fact_* → dim_facility | `facility_id` | many-to-one, all records match (enforced by DQ10 / FK checks) |
| fact_encounter, fact_bed_day → dim_department | `dept_id` | many-to-one |
| fact_encounter, fact_claim → dim_payer | `payer_id` | many-to-one |
| fact_encounter → dim_diagnosis_group | `drg_group_id` | many-to-one, some records match (ED rows have no DRG) |
| fact_claim → fact_encounter | `encounter_id` | many-to-one, all records match (orphans quarantined upstream, DQ04) |
| dim_facility → dim_security_entitlement | `facility_id` | one-to-many (RLS) |

**Grain:** fact_encounter = one row per encounter (IP, OP, ED visit); fact_bed_day = one row per inpatient
encounter per occupied midnight (census); fact_ed_visit = one row per ED arrival; fact_claim = one row per claim
(ED charges of admitted patients roll into the IP claim); fact_or_case = one OR case; fact_survey = one response.

## Extract vs live

| Choice | Decision | Why |
|---|---|---|
| Mode | **Extract (Hyper)** for both sources | Sub-second dashboards at 1600×900 with ~25 sheets; warehouse compute not woken for every view |
| Refresh trigger | Pipeline calls the Tableau REST API ("run extract refresh task") **only when the DQ gate passes** | Dashboards keep the last good data instead of showing a half-loaded day |
| Incremental | `fact_bed_day`, `fact_ed_visit`, `fact_claim` incremental on load date; full refresh weekly | Claims change status after submission, so a weekly full refresh picks up adjudication updates |
| Live (exception) | None in scope; a live connection to `vw_census_network_daily` is an option for a bed-board use case | Intraday census needs a streaming ADT feed (roadmap) |
| Extract filters | `in_reporting_period = TRUE`; aggregate extract for `hc_quality_published` | Smaller extracts; nothing outside the governed window |

## Row-level security

1. **Entitlement table** `dim_security_entitlement(username, facility_id, role)` — maintained by the data owner,
   `ALL` expanded to every facility in SQL (see `sql/01_dimensions.sql`). Synthetic users in
   `sample-data/security_entitlements.csv`.
2. **Preferred (Tableau Cloud with Data Management):** a virtual connection with a **data policy**
   `USERNAME() = [username] OR ISMEMBEROF('HC_Network_All_Facilities')` applied to every table that carries
   `facility_id`; workbooks connect through the virtual connection so the policy cannot be bypassed in a workbook.
3. **Fallback:** relate the entitlement table on `facility_id` and add the data-source filter `[RLS Allowed] = TRUE`
   (calculation in `calculated_fields.md`) before publishing; workbook authors get "Connect" but not "Download data
   source" permission.
4. Department-level restriction (e.g. ICU managers) uses the same pattern with `dept_id` in the entitlement table.
5. Extracts honour the policy because the filter is part of the published source; user filters are never added
   inside individual workbooks.

## Certification checklist (before Prod)

- Row counts and KPI totals reconcile to `python/outputs/metrics.json` for the same as-of date.
- All BLOCK DQ checks pass (`dq_results`).
- Field descriptions populated from the KPI dictionary (`docs/governance.md`); hidden: technical keys, `patient_id`
  in `hc_quality_published`.
- Permissions: Prod project locked; "View underlying data" and "Download full data" denied for viewer groups.
