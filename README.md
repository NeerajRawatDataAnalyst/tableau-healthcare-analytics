# Hospital Network Analytics on Tableau — Reference Architecture

**Capacity, length of stay, readmissions, ED flow, OR utilisation and revenue cycle for a multi-hospital network — one governed SQL layer, privacy built in, delivered in Tableau Cloud.**

![Tableau](https://img.shields.io/badge/Tableau-Cloud-E97627?logo=tableau&logoColor=white)
![SQL](https://img.shields.io/badge/SQL-cloud--neutral%20warehouse-336791)
![DuckDB](https://img.shields.io/badge/DuckDB-local%20runner-FFF000?logo=duckdb&logoColor=black)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![scikit-learn](https://img.shields.io/badge/scikit--learn-logistic%20regression-F7931E?logo=scikitlearn&logoColor=white)
![Tests](https://img.shields.io/badge/pytest-34%20passed-brightgreen)
![Data](https://img.shields.io/badge/data-100%25%20synthetic-lightgrey)

---

## Executive Summary

A reference architecture and working demo for hospital-network analytics. Source extracts (ADT/encounters, ED
tracking, OR scheduling, claims and remittance, patient-experience surveys) land in a cloud SQL warehouse and flow
through staging → star schema → governed KPI views → **small-cell-suppressed reporting views**. A data-quality gate
decides whether Tableau Cloud extracts refresh. A Python job adds a 30-day readmission-risk model and a daily census
forecast with a back-test.

Everything runs locally: a deterministic generator (seed 42) creates a synthetic 3-hospital network over 24 months
(2024–2025) with planted signals; the same SQL runs in DuckDB; 34 pytest tests pin the business rules; the runner
writes every number shown below to `python/outputs/metrics.json`. The Tableau workbook is a design spec
([`tableau/`](tableau/)) with dashboard mockups rendered from the demo data.
One-page CIO/CMO view: [`executive-summary/EXECUTIVE_SUMMARY.md`](executive-summary/EXECUTIVE_SUMMARY.md).

## Business Challenge

| Pain point | Consequence |
|---|---|
| Census, ED, OR and billing data in separate systems | No single answer to "are we going to run out of beds, and why?" |
| LOS reported as a raw average | Case-mix changes hide units that genuinely keep patients longer than expected |
| Readmissions counted differently by each team | Planned returns, transfers and AMA discharges inflate or deflate the rate; no trusted list for outreach |
| Denials found at month-end | Prior-authorization problems with one payer surface as cash-flow surprises |
| Winter surge managed by intuition | Elective schedules and staffing react late |
| Small patient counts in shared reports | Re-identification risk in unit-level and quarterly cuts |

## Solution Architecture

```mermaid
flowchart LR
    subgraph Sources["Source extracts (synthetic here)"]
        ADT["ADT / encounters"]
        ED["ED tracking"]
        OR["OR scheduling"]
        CLM["Claims + remittance"]
        SRV["Patient surveys"]
    end
    LAND["Landing zone"]
    subgraph WH["Cloud SQL warehouse (DuckDB locally)"]
        STG["raw -> staging + quarantine"]
        STAR["Star schema"]
        VW["vw_* KPI views"]
        RPT["rpt_* suppressed views"]
        DQ["DQ gate (15 checks)"]
    end
    PY["Python: readmission model + census forecast"]
    subgraph TC["Tableau Cloud"]
        PDS["Certified published data sources (Hyper extracts, RLS)"]
        DB["5 dashboards + subscriptions + alerts"]
    end
    ADT --> LAND
    ED --> LAND
    OR --> LAND
    CLM --> LAND
    SRV --> LAND
    LAND --> STG --> STAR --> VW --> RPT --> DQ
    VW --> PY
    DQ -- "all BLOCK checks pass" --> PDS --> DB
```

The warehouse is the system of record for every KPI rule; Tableau aggregates additive columns and never
re-implements readmission, LOS or suppression logic. Extract refresh is **event-driven** (after the DQ gate), so a
bad load never reaches a dashboard. More views: [`architecture/README.md`](architecture/README.md).

## Data Architecture

```mermaid
flowchart LR
    RAW["raw_* (13 tables, VARCHAR)"] --> STG["stg_* typed + quarantine_*"]
    STG --> DIM["7 dimensions: date, facility, department, payer, diagnosis group, provider, patient"]
    STG --> FACT["6 facts: encounter, bed-day census, ED visit, claim, OR case, survey"]
    DIM --> VW["vw_* KPI views"]
    FACT --> VW
    VW --> RPT["rpt_* (n < 11 suppressed)"]
    VW --> DQ["dq_results"]
    RPT --> DQ
```

| Fact | Grain | Demo rows |
|---|---|---|
| `fact_encounter` | one encounter (IP / OP / ED visit) | 108,120 (27,451 IP · 18,897 OP · 61,772 ED) |
| `fact_bed_day` | one inpatient encounter × occupied midnight | 124,270 |
| `fact_ed_visit` | one ED arrival | 61,772 |
| `fact_claim` | one claim (IP and OP; ED charges of admitted patients roll into the IP claim) | 45,761 |
| `fact_or_case` | one operating-room case | 16,796 |
| `fact_survey` | one patient-experience response | 5,921 |

## Analytics Architecture

```mermaid
flowchart LR
    VW["vw_* views"] --> OPS["hc_operations (restricted, row level)"]
    RPT["rpt_* views"] --> PUB["hc_quality_published (aggregated, suppressed)"]
    ML["model + forecast outputs"] --> PUB
    OPS --> P2["Capacity & Flow"]
    OPS --> P3["LOS & Readmissions"]
    PUB --> P1["Executive Overview"]
    PUB --> P4["Revenue Cycle"]
    PUB --> P5["Forecast & Risk"]
    P1 --> SUB["Subscriptions / data-driven alerts / Pulse"]
```

## Technology Stack

| Layer | Technology | Why chosen |
|---|---|---|
| Storage & compute | Cloud SQL warehouse (Snowflake, BigQuery, Redshift, Synapse or Postgres); DuckDB locally | SQL layers are plain ANSI-leaning SQL; DuckDB lets reviewers run them with no cloud account |
| Transformation | Layered SQL files (`sql/00`–`04`) run by a Python runner | Readable, diff-able, testable; easy to move into dbt or warehouse tasks |
| Data quality | SQL checks into `dq_results`, BLOCK/WARN/INFO | Gate lives next to the data; same checks in CI and production |
| ML / forecasting | Python 3.12, pandas, scikit-learn, numpy | Logistic regression and OLS are explainable to clinicians and finance |
| BI | Tableau Cloud: published data sources, Hyper extracts, RLS, subscriptions, data-driven alerts | One BI tool, governed sources, strong highlight/LOD analysis for clinical operations |
| Testing | pytest (34 tests) | Business rules pinned with hand-made cases |
| Mockups | Node + headless Edge | Dashboard previews from measured numbers, no Tableau licence needed to review |

## Data Engineering

**Sources.** Five synthetic extracts mirroring ADT/encounters, ED tracking, OR scheduling, claims with adjudication
and remittance status, and survey responses, plus reference tables (facilities, units with staffed beds, payers,
DRG-like groups with expected LOS, CARC-style denial reasons, entitlements). 13 CSV files, 12.6 MB, largest 3.7 MB.

**ETL pipeline.** Files are loaded unchanged into `raw_*` (all VARCHAR) so nothing is lost on a type error;
`00_staging.sql` types and trims, and routes impossible rows to `quarantine_encounters` / `quarantine_claims` with a
reason code.

**ELT pipeline.** `01_dimensions.sql` builds conformed dimensions (including the entitlement table for RLS);
`02_facts.sql` builds six facts — the census fact expands each inpatient stay into one row per occupied midnight
with a range join, treating open stays as occupying beds through the as-of date; `03_kpi_views.sql` holds the
governed KPI logic and the suppressed `rpt_*` views.

**Data quality.** `04_dq_checks.sql`: discharge ≥ admit, two census reconciliations, orphan claims, suppression
applied, uniqueness, claim-amount ordering, denial reasons, FK validity, ED timing (BLOCK); ED-to-IP linkage and
surge occupancy (WARN); quarantine counts (INFO). Details: [`docs/data-quality.md`](docs/data-quality.md).

**Data validation.** Hand-made fixtures in `python/tests/` validate the rules row by row (day 30 vs day 31,
elective returns, AMA/transfer/expired exclusions, leap-day LOS, 10 vs 11 suppression boundary).

**Monitoring.** Run timings, DQ history, quarantine volume, extract refresh status, model AUC/calibration and
forecast MAPE vs baseline — see [`docs/monitoring.md`](docs/monitoring.md).

**Performance tuning.** Census computed once at unit-day grain in SQL (not in Tableau); `rpt_*` views pre-aggregate
to the published grain; extracts are filtered to the reporting period with incremental refresh on load date for
large facts. Local full build: 2.3 s.

**Portability.** DuckDB-specific functions are flagged in each SQL header: `date_diff` (→ `DATEDIFF`),
`generate_series` (→ calendar table), `median`/`quantile_cont` (→ `PERCENTILE_CONT … WITHIN GROUP`), `last_day`
(→ `EOMONTH`/`LAST_DAY`), `GROUP BY ALL`, date + integer arithmetic (→ `DATEADD`).

## BI & Semantic Layer (Tableau)

### KPIs

| KPI | Definition | 2025 demo value |
|---|---|---|
| Inpatient discharges | IP encounters discharged in period | 13,652 |
| ALOS | Σ LOS midnights ÷ Σ discharges | 4.60 days |
| LOS O/E | Σ actual LOS ÷ Σ expected LOS (DRG group) | 1.107 |
| 30-day readmission rate | Unplanned IP return 0–30 days after an eligible index discharge ÷ eligible index stays (Jan–Nov) | 13.5 % (1,602 / 11,852) |
| Occupancy / ADC | Midnight census ÷ staffed beds | 77.0 % / 172.4 |
| ED median door-to-provider | Arrival → first provider, median (LWBS excluded) | 28 min |
| LWBS rate | Left without being seen ÷ ED arrivals | 3.05 % |
| OR utilisation | Weekday in-room minutes ÷ (rooms × 600 min) | 62.0 % |
| Top-box % | Survey rating 9–10 ÷ responses | 61.2 % |
| Initial denial rate | Denied at first adjudication ÷ adjudicated claims | 6.9 % |
| Days in A/R | Open A/R ÷ avg daily allowed (trailing 90 days), as of 2025-12-31 | 33.9 |
| Net collection rate | Paid ÷ allowed, closed claims | 91.2 % |

### Key Tableau calculations

```tableau
// LOS O/E — ratio of sums, valid at any grain
SUM([Los Days]) / SUM([Expected Los Days])

// FIXED LOD: admissions per patient across the network (high-utiliser segment)
{FIXED [Patient Id] : COUNTD(IF [Encounter Type] = "IP" THEN [Encounter Id] END)}

// EXCLUDE LOD: network denial rate as a reference value on a by-payer view
{EXCLUDE [Payer Name] : SUM([Initially Denied Claims]) / SUM([Adjudicated Claims])}

// INCLUDE LOD: average of facility-level O/E ratios when the view is at network level
AVG({INCLUDE [Facility Id] : SUM([Los Days]) / SUM([Expected Los Days])})

// Table calc: denial-reason Pareto
RUNNING_SUM(SUM([Denied Claims])) / TOTAL(SUM([Denied Claims]))

// Table calc: census moving average driven by a parameter
WINDOW_AVG(SUM([Midnight Census]), -([p_Trend Window] - 1), 0)

// Row level: LOS reconciliation check against the warehouse column
IF [Encounter Type] = "IP" AND NOT ISNULL([Discharge Date])
THEN DATEDIFF('day', [Admit Date], [Discharge Date])
END

// Defence-in-depth suppression on top of the rpt_* views
IF SUM([Index Stays]) >= [p_Min Cell Size] OR SUM([Index Stays]) = 0 THEN SUM([Index Stays]) END

// Row-level security (data-source filter = TRUE)
ISMEMBEROF("HC_Network_All_Facilities") OR [Username] = USERNAME()
```

All calculations with their purpose: [`tableau/calculated_fields.md`](tableau/calculated_fields.md).

### Data source & relationships

Two certified published data sources: **`hc_operations`** (restricted analysts; facts and dimensions in Tableau's
multi-fact relationship model, each fact at its own grain, shared date/facility/department/payer dimensions) and
**`hc_quality_published`** (aggregated `rpt_*` and KPI views for executives and subscriptions). Both are Hyper
extracts refreshed by the pipeline after the DQ gate; RLS uses an entitlement table by facility (and optionally
unit) through a Tableau Cloud data policy, with a data-source filter as fallback. Full design:
[`tableau/data_source.md`](tableau/data_source.md).

### Dashboard Pages

| # | Dashboard | Purpose · key visuals |
|---|---|---|
| 1 | Executive Overview | Network health in one screen · BANs with YoY, admissions by facility, census vs staffed beds, readmission by facility, payer mix, top-box |
| 2 | Capacity & Flow | Where beds and the ED are under pressure · unit × month occupancy highlight table, door-to-provider, LWBS, OR utilisation, arrivals by hour |
| 3 | LOS & Readmissions | Which units and DRGs drive excess days and returns · O/E by unit with highlight action, O/E by DRG, suppressed unit × quarter readmission table |
| 4 | Revenue Cycle | Where cash is stuck · denial rate by payer and month, denial-reason Pareto, days in A/R, billed → allowed → paid |
| 5 | Forecast & Risk | What happens next · census actual vs back-test vs forward forecast, MAPE by origin, ROC, decile calibration |

Workbook spec (sheets, filters, parameters, actions): [`tableau/README.md`](tableau/README.md) — status: design spec, .twbx to be added.

### Executive Reporting

- Tableau Cloud **subscriptions**: Executive Overview (PNG + PDF) every Monday 07:00 to the executive group, sent
  when the extract refresh succeeds.
- **Data-driven alerts**: occupancy > 95 %, facility LWBS > 3 %, payer initial denial rate > 10 %, unit LOS O/E > 1.25.
- Optional **Tableau Pulse** metrics on the certified source for ALOS, readmission rate and denial rate.
- Subscriptions and alerts run only on suppressed views, so emails never contain row-level or small-cell data.

## Dashboard Snapshots

> Design mockups rendered from demo data — not Tableau screenshots. Every value comes from `python/outputs/metrics.json`.

![Executive Overview](dashboard-screenshots/01-executive-overview.png)
![Capacity & Flow](dashboard-screenshots/02-capacity-and-flow.png)
![LOS & Readmissions](dashboard-screenshots/03-los-and-readmissions.png)
![Revenue Cycle](dashboard-screenshots/04-revenue-cycle.png)
![Forecast & Risk](dashboard-screenshots/05-forecast-and-risk.png)

## Security

HIPAA-aware **design, not a compliance certification**: PHI minimisation (synthetic/tokenised patient key, birth
year only, no names/addresses/MRN/free text), two de-identification tiers (restricted row-level vs aggregated
suppressed), small-cell suppression n < 11 enforced in SQL, by BLOCK checks and in Tableau, RLS by facility/unit,
SSO + MFA, no underlying-data download for viewers, warehouse and Tableau audit logs, BAAs required with vendors.
Details: [`docs/security.md`](docs/security.md).

## Governance

Named owners per domain, a KPI dictionary implemented once in SQL, certified Tableau data sources with a checklist,
change control through pull requests that touch both the rule and its test. See [`docs/governance.md`](docs/governance.md).

## Scalability

- Facts are additive and partitionable by date; the bed-day expansion is linear in patient-days (~125k rows here,
  ~2–5M/yr for a 20-hospital system — comfortable for any cloud warehouse and Hyper).
- Adding a facility is reference data (facility, units, staffed beds, entitlements), not code.
- `rpt_*` views keep extract size bounded by the published grain, not by encounter volume.

## Cost Optimization

- Extracts instead of live queries: warehouse compute runs once per load, not per dashboard view.
- Event-driven refresh avoids wasted refreshes on failed loads; incremental refresh for the largest facts.
- Viewer licences for most users (subscriptions + alerts); Creator/Explorer only for analysts.
- Simple models (logistic regression, OLS) train in under a second — no dedicated ML infrastructure needed.

## Demo Results

All numbers were **measured** by `python/run_local.py` on the synthetic dataset (seed 42, as of 2025-12-31) and
stored in [`python/outputs/metrics.json`](python/outputs/metrics.json). They demonstrate the method, not any real
hospital.

**Headline KPIs (calendar 2025 vs 2024)**

| KPI | 2025 | 2024 |
|---|---|---|
| Inpatient discharges | 13,652 | 13,593 |
| ALOS (days) | 4.60 | 4.47 |
| LOS O/E | 1.107 | 1.071 |
| 30-day readmission rate (Jan–Nov index discharges) | 13.5 % | 12.5 % |
| Occupancy (ADC) | 77.0 % (172.4) | 74.1 % (166.0) |
| ED visits · median door-to-provider · LWBS | 30,634 · 28 min · 3.05 % | 31,138 · 28 min · 3.01 % |
| OR utilisation | 62.0 % | 60.9 % |
| Top-box % | 61.2 % | 60.3 % |
| Initial denial rate | 6.9 % | 6.9 % |
| Billed / allowed / paid to date | $248.0M / $91.0M / $75.1M | $240.9M / $88.4M / $80.0M |

Days in A/R at 2025-12-31: 33.9 (Commercial Plan B 53.0, Self-pay 84.3, Medicare 24.1).

**Planted signals — all recovered by the pipeline**

| Planted in the generator | Recovered by SQL/Python | Evidence |
|---|---|---|
| LOS drift of +30 % over 24 months in F02 Medicine | Unit with the steepest LOS O/E slope = **F02-MED** | O/E 1.11 (H1 2024) → 1.38 (H2 2025), +24.6 %; slope +0.179/yr vs next highest +0.067; median change in other units ≈ 0 % |
| Commercial Plan B high denials, mostly prior auth | Highest initial denial rate = **P04**, top reason **CO-197** | 16.5 % vs 5.9 % median of other insured payers; 55 % of its denials are CO-197 |
| Winter respiratory surge | Dec–Feb census above summer, peak in winter | 186.6 vs 147.3 average midnight census (+26.7 %), peak month February |
| ED crowding at F03 | Highest LWBS and door-to-provider = **F03** | LWBS 7.2 % vs 1.5 % / 2.6 %; median 41 vs 24 / 28 min |
| 6 swapped admit/discharge dates, 4 orphan claims | Quarantined in staging | 6/6 and 4/4 (plus 6 claims of the quarantined encounters) |

**Readmission-risk model** (logistic regression; train = index discharges before 2025-07-01, test = Jul–Nov 2025)

| Metric | Value |
|---|---|
| Rows (train / test) | 19,578 / 5,263 |
| Base rate (test) | 13.1 % |
| AUC test (train) | **0.757** (0.739) |
| Brier score (test) | 0.100 |
| Top-decile readmission rate | 42.7 % (3.25× base rate) |

Synthetic readmissions follow a known logistic process, so real-world AUCs are typically lower (published
readmission models often land around 0.65–0.75).

**Census forecast** (OLS trend + day-of-week + annual Fourier, 28-day horizon, 6 monthly origins Jul–Dec 2025)

| Method | Mean MAPE |
|---|---|
| Model | **6.30 %** |
| Seasonal naive (same weekday last week) | 7.13 % |
| Same weekday last year (t − 364) | 8.84 % |

The model is best at 5 of 6 origins (November 2025: 9.9 % vs 8.2 % seasonal naive).

**Engineering:** 34 pytest tests pass; 11/11 BLOCK DQ checks pass, 2 WARN (4 admitted ED visits whose inpatient
encounter was quarantined; 761 unit-days above 110 % of staffed beds), 2 INFO; suppression hides 22 of 104
unit-quarter readmission cells, 80 of 984 DRG-facility-month LOS cells and 113 of 310 unit-month survey cells;
full local build 2.3 s (DuckDB, laptop).

## Target Outcomes & Business Impact

Targets for a real deployment — none are measured results.

| Dimension | Target outcome | How measured |
|---|---|---|
| Strategic | One trusted capacity, quality and revenue view for the network leadership meeting | Share of exec-meeting metrics sourced from certified data sources; manual packs retired |
| Operational | 0.2–0.4 day ALOS reduction in pilot units; LWBS below 2 % at every ED | LOS O/E vs 6-month pre-go-live baseline at constant DRG mix; monthly LWBS |
| Financial | 20–30 % fewer prior-auth denials for the worst payer; 3–5 fewer days in A/R | CO-197 denials per 1,000 claims vs baseline; month-end days in A/R vs trailing 6 months |
| Technology | Dashboards refreshed by 07:00 daily with zero half-loaded days | Refresh job telemetry; count of BLOCK failures that reached Prod (target 0) |
| Data maturity | One KPI dictionary; zero small-cell disclosures | KPI definitions owned and tested; DQ05 failures per quarter = 0 |

## Key Learnings & Design Decisions

### Technical
- Store **additive** columns (LOS days, expected days, bed-days, minutes, counts) and compute ratios at query time — the only way O/E, occupancy and utilisation stay correct at every Tableau grain.
- Census belongs in SQL at unit-day grain; computing it from admit/discharge dates inside Tableau is slow and easy to get wrong at open stays.
- Readmission index rules are the whole metric: the tests pin day 0, day 30 vs 31, elective returns, AMA/transfer/expired exclusions and the follow-up window.

### Architecture
- Two published data sources (restricted row-level vs suppressed aggregates) is simpler and safer than one source with many permission rules.
- Event-driven extract refresh behind a DQ gate means a bad load shows yesterday's numbers, not wrong ones.
- Keep forecasting in Python and publish the result as data, so the dashboard shows the same model that was back-tested.

### Governance
- Suppression is enforced three times (SQL, BLOCK check, Tableau calc); a single layer is too easy to bypass with a new sheet.
- The KPI dictionary is code: changing a definition means changing a SQL view and its test in the same pull request.
- Quarantine with reason codes turns source-data problems into tickets instead of silent row loss.

### Stakeholder
- Clinicians accept LOS O/E with the denominator shown; a raw ALOS comparison across units starts an argument about case mix.
- Revenue-cycle teams want the reason, not just the rate: the denial Pareto by payer is what triggers the payer escalation.
- Show "<11" explicitly instead of blank cells so users understand why a number is missing.

### Cost Optimization
- Extracts at the published grain keep Tableau fast and warehouse spend predictable.
- Subscriptions and alerts give most users what they need with viewer licences.

### Scalability
- New hospitals are reference data plus entitlements; no SQL or workbook change.
- The multi-fact relationship model lets new facts (e.g. lab turnaround) join shared dimensions without rebuilding existing sheets.

### AI Adoption
- Start with an explainable model and an honest baseline: the census model only modestly beats seasonal naive (6.30 % vs 7.13 % MAPE), and the dashboard says so.
- Report AUC with calibration by decile; case managers act on "4 in 10 of this list come back", not on an AUC.
- Risk scores are decision support for discharge planning with human review, and stay in the restricted data source.

## Enterprise Frameworks

- [Governance](docs/governance.md) · [Security (HIPAA-aware design)](docs/security.md) · [Data Quality](docs/data-quality.md)
- [Monitoring](docs/monitoring.md) · [CI/CD](docs/ci-cd.md) · [Roadmap](docs/roadmap.md)
- [Architecture views](architecture/README.md) · [Tableau workbook spec](tableau/README.md) · [Published data sources](tableau/data_source.md) · [Calculated fields](tableau/calculated_fields.md)

## Repository Structure

```
tableau-healthcare-analytics/
├── README.md
├── architecture/README.md          # 6 Mermaid views: business, solution, data, ETL, analytics, security
├── sample-data/                    # 13 synthetic CSVs (12.6 MB, each < 5 MB), seed 42
├── sql/
│   ├── 00_staging.sql              # raw -> typed staging + quarantine
│   ├── 01_dimensions.sql           # date, facility, department, payer, diagnosis group, provider, patient, entitlements
│   ├── 02_facts.sql                # encounter, bed-day census, ED visit, claim, OR case, survey
│   ├── 03_kpi_views.sql            # vw_* KPI views, readmission index rules, rpt_* suppressed views
│   └── 04_dq_checks.sql            # dq_results gate (15 checks)
├── python/
│   ├── generate_data.py            # deterministic generator with planted signals
│   ├── pipeline.py                 # load raw + run SQL layers in DuckDB
│   ├── readmission_model.py        # logistic regression, time-based hold-out
│   ├── census_forecast.py          # OLS forecast + rolling-origin back-test
│   ├── run_local.py                # end-to-end runner -> outputs/metrics.json
│   ├── outputs/metrics.json        # measured results
│   └── tests/                      # 34 pytest tests
├── tableau/                        # workbook spec, data sources, calculated fields (no binaries)
├── dashboard-screenshots/          # 5 design mockups (PNG) + README
├── tools/                          # mockup renderer (Node) + headless Edge screenshot script
├── executive-summary/EXECUTIVE_SUMMARY.md
├── docs/                           # governance, security, data quality, monitoring, CI/CD, roadmap
└── .gitignore
```

## Quick Start

Windows / PowerShell, from the repository root:

```powershell
python -m venv .venv      # Python 3.12; or by full path: & "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r python\requirements.txt

.\.venv\Scripts\python.exe python\generate_data.py     # ~10 s -> sample-data\ (already committed; identical output)
.\.venv\Scripts\python.exe python\run_local.py         # SQL layers + DQ gate + model + forecast -> python\outputs\metrics.json
.\.venv\Scripts\python.exe -m pytest python -q          # 34 passed
.\.venv\Scripts\python.exe python\run_local.py --db hc.duckdb   # optional: keep the database to explore (gitignored)

node tools\render_mockups.js                            # optional: rebuild dashboard mockups
powershell -ExecutionPolicy Bypass -File tools\screenshot_mockups.ps1
```

Cloud deployment (not exercised in this repo): run `sql/00`–`04` in the target warehouse (adjust the
DuckDB-specific functions listed under Portability), schedule `run_local.py`'s model and forecast steps, and build
the Tableau data sources and workbook from [`tableau/`](tableau/).

> Reference architecture built on synthetic data for portfolio purposes. No client or production data is included.
