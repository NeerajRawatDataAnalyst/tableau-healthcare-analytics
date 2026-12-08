# Tableau Workbook Design Spec — `HC_Network_Performance`

**Status: design spec — .twbx to be added.** No Tableau binaries are committed. Every sheet below maps to a
view in `sql/03_kpi_views.sql`; the dashboard mockups in [`../dashboard-screenshots/`](../dashboard-screenshots/) were
rendered from the same demo numbers (they are not Tableau screenshots).

Related specs: [`data_source.md`](data_source.md) (published data sources, relationships, RLS, extracts) ·
[`calculated_fields.md`](calculated_fields.md) (all calculations, parameters).

## Target platform

| Item | Design |
|---|---|
| Server | Tableau Cloud, one site; projects `HC / Dev`, `HC / Prod` (locked permissions on Prod) |
| Data sources | `hc_operations` (multi-fact relationship model, restricted audience) and `hc_quality_published` (suppressed `rpt_*` views, broad audience) — both **certified** |
| Refresh | Hyper extracts refreshed after the warehouse DQ gate passes (pipeline calls the REST API, not a fixed schedule) |
| Canvas | 1600 × 900 fixed size; filters on a right-hand column; one workbook, five dashboards shown as tabs |
| Style | Tableau 10 palette; red only for the outlier/attention mark; ratios always shown with their denominator |

## Dashboards

### 1. Executive Overview  (`01-executive-overview.png`)
| Sheet | Marks / encoding | Source |
|---|---|---|
| BAN row (7) | Text: discharges, ALOS, LOS O/E, 30-day readmission rate, occupancy, top-box %, initial denial rate; YoY delta via `LOOKUP` | `hc_operations` |
| Admissions by Month | Stacked bar, `MONTH(Admit Date)` × `COUNTD(Encounter Id)`, colour = Facility | `fact_encounter` (IP) |
| Daily Midnight Census | Area = `SUM(Midnight Census)`, dashed reference line = staffed beds | `vw_census_network_daily` |
| Readmission Rate by Facility | Bar + label "rate (readmits / index)", reference line = network (EXCLUDE LOD) | `rpt_readmission_unit_quarter` |
| Payer Mix | Bar, percent of total (table calc `PERCENT_OF_TOTAL` equivalent) | `fact_encounter` |
| Top-Box % by Facility | Bar with `n` in label | `rpt_satisfaction_unit_month` |

### 2. Capacity & Flow  (`02-capacity-and-flow.png`)
| Sheet | Marks / encoding |
|---|---|
| Occupancy Highlight Table | Square marks, rows = Dept, columns = `MONTH(Census Date)`, colour = `[Occupancy %]` (sequential, centre at `[p_Occupancy Threshold]`) |
| ED Median Door-to-Provider | Line by facility, `MEDIAN([Door To Provider Min])` |
| ED LWBS % | Line by facility, constant reference line = `[p_LWBS Goal]` |
| OR Utilisation | Line by facility, reference line = 75 % target |
| ED Arrivals by Hour | Stacked bar `[Arrivals per Day]` by `DATEPART('hour', [Arrival Ts])` |

### 3. LOS & Readmissions  (`03-los-and-readmissions.png`)
| Sheet | Marks / encoding |
|---|---|
| LOS O/E by Unit | Line per Dept; highlight action on Dept (others grey); months with < 11 discharges hidden |
| LOS O/E by DRG Group | Sorted bar, reference line at 1.0 |
| Readmission Rate by Unit × Quarter | Highlight table from `rpt_readmission_unit_quarter`; NULL cells show "<11" via `[Readmit Rate Label]` |
| Readmission Rate by DRG Group | Sorted bar with "(readmits / index)" label |

### 4. Revenue Cycle  (`04-revenue-cycle.png`)
| Sheet | Marks / encoding |
|---|---|
| BAN row (6) | Billed, allowed, paid, net collection %, initial denial rate, days in A/R |
| Denial Rate by Payer | Bar, colour = `[Is Outlier Payer]` (rate > EXCLUDE-LOD network rate × 1.5) |
| Denial Rate by Month | Line by payer; current month excluded (`[Is Complete Month]`) |
| Days in A/R by Payer | Bar from `vw_ar_days` at `MAX([As Of])` |
| Top Denial Reasons | Pareto: bar + `RUNNING_SUM` share line (dual axis) |
| Billed → Allowed → Paid | Side-by-side bars by payer (Measure Names / Measure Values) |

### 5. Forecast & Risk  (`05-forecast-and-risk.png`)
| Sheet | Marks / encoding |
|---|---|
| Census Actual vs Forecast | Dual-axis line; forecast rows come from a `census_forecast` table written by the Python job (Tableau's built-in exponential smoothing is **not** used, so the back-test and the dashboard show the same model) |
| Back-test by Origin | Text table of MAPE vs seasonal naive and last-year baselines |
| ROC / Decile Lift | From `ml_readmission_eval` table (planned; the demo writes the same values to `python/outputs/metrics.json`) |

## Filters, parameters and actions

| Control | Type | Applies to |
|---|---|---|
| Facility | Multi-select filter on `dim_facility[Facility Id]` (context filter so RLS + filter compose predictably) | all sheets using related data source |
| Period | Relative/range date filter on `dim_date[Date]` | all dashboards |
| Payer | Multi-select on `dim_payer[Payer Name]` | Executive, Revenue Cycle |
| Unit | Multi-select on `dim_department[Dept Label]` | Capacity, LOS |
| `[p_Occupancy Threshold]` | Float parameter (0.85) | occupancy colour midpoint + alert |
| `[p_Metric]` | String list parameter | metric swap on trend sheets (CASE calc) |
| `[p_Min Cell Size]` | Integer parameter, fixed 11, not exposed | defence-in-depth suppression calc |
| Highlight action | Select Dept on "LOS O/E by Unit" → highlights same Dept on every sheet | Dashboard 3 |
| Filter action | Click a payer bar → filters denial reasons and A/R | Dashboard 4 |
| Go-to-sheet action | BAN click → detail dashboard | Dashboard 1 |
| Set action | `[s_Selected Units]` drives "selected vs rest" colouring | Dashboards 2–3 |

## Executive reporting

- **Subscriptions** (Tableau Cloud): Executive Overview PNG + PDF to the network executive group every Monday 07:00,
  sent only after the Sunday extract refresh succeeded ("send when data refreshes").
- **Data-driven alerts** on continuous axes: network occupancy > 95 %, any facility LWBS > 3 %, any payer initial
  denial rate > 10 %, LOS O/E of any unit > 1.25 for the month.
- **Tableau Pulse** (optional): metrics defined on the certified data source for ALOS, readmission rate and denial
  rate, giving owners a digest with drivers.
- Subscriptions and alerts are configured only on `hc_quality_published` views (suppressed, no row-level data).
