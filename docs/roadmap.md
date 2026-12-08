# Roadmap

| Phase | Scope | Exit criteria |
|---|---|---|
| 0 — Demo (this repo) | Synthetic data, SQL layers, DQ gate, suppression, model, forecast, Tableau design spec, mockups | 34 tests pass; planted signals recovered |
| 1 — Pilot (one facility, ~10 weeks) | Real ADT/ED/claims extracts into a Dev warehouse; `hc_quality_published` + Executive and Capacity dashboards | Census reconciles to ADT report for 20 consecutive days; owner sign-off on KPI dictionary |
| 2 — Network rollout | All facilities, RLS by facility/unit, subscriptions and alerts, revenue-cycle dashboard | Days in A/R and denial rate reconcile to finance month-end within 1 % |
| 3 — Predictive | Readmission scores table + outreach list, census forecast table, monitoring | Prospective AUC ≥ 0.70 over 3 months; forecast beats seasonal naive |
| 4 — Near-real-time | Streaming ADT for an intraday bed board (live connection) | Census latency < 15 min |

## Known gaps / backlog

- Complementary (secondary) small-cell suppression for totals.
- Transfer chains (acute-to-acute) are excluded from index stays rather than merged into one episode.
- Inpatient unit transfers are not modelled (each stay has one unit); bed-days by unit are therefore approximate.
- ED treat-and-release claims are out of scope (claims cover IP and OP encounters).
- Model scores are not yet written to a warehouse table; the demo writes evaluation metrics to JSON.
- Planned-readmission logic uses admit source only; a procedure-based planned-readmission algorithm is needed in production.
- Tableau `.twbx` / `.tdsx` to be built from the spec in `tableau/`.
