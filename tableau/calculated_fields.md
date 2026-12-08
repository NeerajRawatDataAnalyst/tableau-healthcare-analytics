# Tableau Calculated Fields & Parameters

Field names follow Tableau's automatic renaming of the warehouse columns (`los_days` → `[Los Days]`).
Business rules that must be identical everywhere (readmission index rules, LOS midnights, suppression, A/R) live
in SQL (`sql/03_kpi_views.sql`); Tableau calculations aggregate those additive columns and never re-implement
the rules with different logic. Ratios are **ratio of sums**, never an average of row-level ratios.

## Parameters

| Parameter | Type | Default | Purpose |
|---|---|---|---|
| `[p_Occupancy Threshold]` | Float, range 0.70–1.00 step 0.01 | 0.85 | Colour midpoint and "over threshold" flag on census sheets |
| `[p_LWBS Goal]` | Float | 0.02 | Reference line on the LWBS sheet |
| `[p_Min Cell Size]` | Integer, fixed list {11} | 11 | Small-cell suppression threshold (defence in depth; SQL already suppresses) |
| `[p_Metric]` | String list: `ALOS`, `LOS O/E`, `Readmission rate`, `Occupancy` | `LOS O/E` | Metric swap on trend sheets |
| `[p_Trend Window]` | Integer, 7 / 14 / 28 | 7 | Moving-average window for daily census |

## Row-level calculations

```tableau
// [LOS Days (calc)]  — midnights between admission and discharge; NULL while still in house
IF [Encounter Type] = "IP" AND NOT ISNULL([Discharge Date])
THEN DATEDIFF('day', [Admit Date], [Discharge Date])
END
```
Purpose: reconciles to the warehouse `los_days`; used only in a QA sheet that must show zero differences.

```tableau
// [Is IP Discharge]
IIF([Encounter Type] = "IP" AND NOT ISNULL([Discharge Date]), 1, 0)
```
Purpose: additive discharge counter so ALOS = SUM(LOS) / SUM(discharges) at any grain.

```tableau
// [Age Band]
IF [Age At Admit] < 18 THEN "0-17"
ELSEIF [Age At Admit] < 45 THEN "18-44"
ELSEIF [Age At Admit] < 65 THEN "45-64"
ELSEIF [Age At Admit] < 80 THEN "65-79"
ELSE "80+"
END
```
Purpose: coarse age bands only — exact age is never displayed (PHI minimisation).

```tableau
// [Season]
CASE MONTH([Census Date])
WHEN 12 THEN "Winter" WHEN 1 THEN "Winter" WHEN 2 THEN "Winter"
WHEN 6 THEN "Summer" WHEN 7 THEN "Summer" WHEN 8 THEN "Summer"
ELSE "Shoulder"
END
```
Purpose: winter-surge comparison on the capacity dashboard.

```tableau
// [Is LWBS]
IIF([Ed Disposition] = "LWBS", 1, 0)
```

```tableau
// [Is Complete Month]  — hides the current (still-adjudicating) month on claim trend sheets
DATETRUNC('month', [Month Start]) < DATETRUNC('month', {FIXED : MAX([Submit Date])})
```

```tableau
// [Days Since Discharge]
DATEDIFF('day', [Discharge Date], TODAY())
```
Purpose: open-claim ageing buckets on the revenue-cycle detail sheet.

## Aggregate KPIs

```tableau
// [ALOS]
SUM([Los Days]) / SUM([Is IP Discharge])
```

```tableau
// [LOS O/E Ratio]
SUM([Los Days]) / SUM([Expected Los Days])
```
Purpose: observed vs expected LOS (expected = DRG-group GMLOS-like benchmark). Ratio of sums.

```tableau
// [Readmission Rate 30d]   (on vw_readmission_index / rpt_readmission_* rows)
SUM([Readmit 30d]) / COUNT([Encounter Id])
```

```tableau
// [Occupancy %]   (on vw_census_daily)
SUM([Midnight Census]) / SUM([Staffed Beds])
```

```tableau
// [Median Door-to-Provider]
MEDIAN([Door To Provider Min])
```

```tableau
// [LWBS %]
SUM([Is LWBS]) / COUNT([Ed Visit Id])
```

```tableau
// [OR Utilisation]
SUM([In Room Minutes]) / SUM([Available Minutes])
```

```tableau
// [Initial Denial Rate]
SUM([Initially Denied Claims]) / SUM([Adjudicated Claims])
```

```tableau
// [Days in A/R]   (on vw_ar_days, filtered to one As Of date)
SUM([Open Ar Amount]) / SUM([Avg Daily Net Revenue])
```

```tableau
// [Top-Box %]
SUM(IIF([Overall Rating 0 10] >= 9, 1, 0)) / COUNT([Survey Id])
```

## Level-of-detail expressions

```tableau
// [Patient IP Admissions]  — FIXED: admissions per patient across the whole network
{FIXED [Patient Id] : COUNTD(IF [Encounter Type] = "IP" THEN [Encounter Id] END)}
```
Purpose: "high utiliser" segment (≥ 4 admissions) independent of the sheet's dimensions or filters
(only context filters apply). Used on the restricted `hc_operations` source only.

```tableau
// [Daily Unit Census]  — FIXED at unit-day grain on fact_bed_day
{FIXED [Dept Id], [Census Date] : COUNT([Encounter Id])}
```

```tableau
// [Peak Census in Month]
{FIXED [Dept Id], DATETRUNC('month', [Census Date]) : MAX([Daily Unit Census])}
```

```tableau
// [Avg Facility LOS O/E]  — INCLUDE: average of facility-level ratios when the view is at network level
AVG({INCLUDE [Facility Id] : SUM([Los Days]) / SUM([Expected Los Days])})
```
Purpose: shows whether one facility drives the network ratio (compare with `[LOS O/E Ratio]`).

```tableau
// [Network Denial Rate]  — EXCLUDE: ignore the payer on the row to get the reference value
{EXCLUDE [Payer Name] : SUM([Initially Denied Claims]) / SUM([Adjudicated Claims])}
```

```tableau
// [Is Outlier Payer]
[Initial Denial Rate] > 1.5 * ATTR([Network Denial Rate])
```
Purpose: colours Commercial Plan B red on the revenue-cycle dashboard without hard-coding a payer.

```tableau
// [Network Readmission Rate]
{EXCLUDE [Facility Id] : SUM([Readmit 30d]) / COUNT([Encounter Id])}
```

## Table calculations

```tableau
// [Census 7-day Moving Avg]   compute using: Census Date
WINDOW_AVG(SUM([Midnight Census]), -([p_Trend Window] - 1), 0)
```

```tableau
// [YoY Change %]   compute using: Month Start (table across), 12-month offset
(ZN(SUM([Is IP Discharge])) - LOOKUP(ZN(SUM([Is IP Discharge])), -12))
/ ABS(LOOKUP(ZN(SUM([Is IP Discharge])), -12))
```

```tableau
// [Denial Pareto Cumulative %]   compute using: Denial Reason Code, sorted by count desc
RUNNING_SUM(SUM([Denied Claims])) / TOTAL(SUM([Denied Claims]))
```

```tableau
// [Unit Rank by LOS O/E]
RANK_DENSE([LOS O/E Ratio], 'desc')
```

## Parameter-driven and display calculations

```tableau
// [Selected Metric]   (metric swap)
CASE [p_Metric]
WHEN "ALOS" THEN [ALOS]
WHEN "LOS O/E" THEN [LOS O/E Ratio]
WHEN "Readmission rate" THEN [Readmission Rate 30d]
WHEN "Occupancy" THEN [Occupancy %]
END
```

```tableau
// [Over Occupancy Threshold]
IIF([Occupancy %] > [p_Occupancy Threshold], "Above threshold", "Within threshold")
```

```tableau
// [Index Stays (suppressed)]   defence in depth on top of the SQL rpt_* views
IF SUM([Index Stays]) >= [p_Min Cell Size] OR SUM([Index Stays]) = 0
THEN SUM([Index Stays])
END
```

```tableau
// [Readmit Rate Label]
IF ISNULL(SUM([Readmission Rate])) THEN "<" + STR([p_Min Cell Size])
ELSE STR(ROUND(SUM([Readmission Rate]) * 100, 1)) + "%"
END
```

## Security calculations

```tableau
// [RLS Allowed]   data-source filter = TRUE  (entitlement table related on Facility Id)
ISMEMBEROF("HC_Network_All_Facilities") OR [Username] = USERNAME()
```
Purpose: viewers see only facilities listed for them in `dim_security_entitlement`; executives in the group see
all. Applied as a data-source filter on the published data source so every workbook inherits it.
See [`data_source.md`](data_source.md) for the preferred Tableau Cloud data-policy variant.
