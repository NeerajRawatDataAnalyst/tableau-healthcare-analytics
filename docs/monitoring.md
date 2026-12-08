# Monitoring

| What | Signal | Threshold / action |
|---|---|---|
| Pipeline run | Duration per SQL layer (runner records timings in `metrics.json`) | > 2× 30-day median → investigate |
| Freshness | Max admit / arrival / submit date vs run date | > 1 day behind → page on-call, keep last extract |
| DQ gate | `dq_results` stored per run | Any BLOCK fail → refresh skipped, owner notified; WARN trend reviewed weekly |
| Quarantine volume | Rows in `quarantine_*` per run | > 0.1 % of input → source-system ticket |
| Extract refresh | Tableau Cloud job status (Admin Insights / REST API jobs endpoint) | Failure → retry once, then alert BI admin |
| Usage | Views per dashboard, subscription delivery failures | Unused sheets reviewed quarterly |
| Readmission model | Monthly AUC and calibration (observed vs predicted by decile) on newly matured index stays | AUC < 0.70 or top-decile observed/predicted outside 0.8–1.2 → retrain review |
| Feature drift | Mean / distribution of `prior_ip_12m`, `chronic_conditions`, DRG mix | Population stability index > 0.2 → review |
| Census forecast | Rolling 28-day MAPE vs seasonal-naive baseline | Model worse than baseline for 2 consecutive months → fall back to baseline and retune |
| Security | Tableau Activity Log exports, permission changes, warehouse bulk reads | Weekly review; unexpected exports investigated |

Demo baseline from the local run (`python/outputs/metrics.json`): all-layer build 2.3 s, DQ checks 0.18 s, model
training 0.3 s, forecast back-test 0.05 s on a laptop with DuckDB — these are local timings, not warehouse SLAs.
