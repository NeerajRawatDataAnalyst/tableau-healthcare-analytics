# Dashboard Mockups

**Design mockups rendered from demo data — not Tableau screenshots.** Each 1600×900 PNG is HTML + inline SVG styled
like a Tableau dashboard, filled with numbers from `python/outputs/metrics.json` (computed by
`python/run_local.py` on the synthetic sample-data), and captured with headless Edge.

| File | Dashboard | Shows |
|---|---|---|
| `01-executive-overview.png` | Executive Overview | 2025 BANs vs 2024, admissions by facility, daily census vs staffed beds, readmission by facility, payer mix, top-box % |
| `02-capacity-and-flow.png` | Capacity & Flow | Unit × month occupancy highlight table, ED door-to-provider, LWBS %, OR utilisation, ED arrivals by hour |
| `03-los-and-readmissions.png` | LOS & Readmissions | LOS O/E by unit (F02-MED highlighted), O/E by DRG group, suppressed unit × quarter readmission table, readmission by DRG |
| `04-revenue-cycle.png` | Revenue Cycle | Billed/allowed/paid, denial rate by payer and month, days in A/R, denial-reason Pareto |
| `05-forecast-and-risk.png` | Forecast & Risk | Census back-test and forward forecast, MAPE by origin, ROC curve, decile calibration |

Re-render (repo root, Windows):

```powershell
.\.venv\Scripts\python.exe python\run_local.py
node tools\render_mockups.js
powershell -ExecutionPolicy Bypass -File tools\screenshot_mockups.ps1
```

The workbook itself is specified in [`../tableau/README.md`](../tableau/README.md) (status: design spec — .twbx to be added).
