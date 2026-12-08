# Security & Privacy — HIPAA-Aware Design

> **This is a design, not a compliance certification.** It shows how the platform would be built to support HIPAA
> Privacy and Security Rule obligations. It has not been audited, and nothing in this repository has been assessed
> against HIPAA, HITRUST or SOC 2. A real deployment needs a covered-entity risk analysis, Business Associate
> Agreements (BAAs) with every cloud vendor that touches PHI, and sign-off from the privacy and security officers.
> All data in this repository is synthetic; there is no real patient data.

## 1. PHI minimisation ("minimum necessary")

| Decision | Implementation in this repo |
|---|---|
| No direct identifiers in the warehouse | No names, addresses, phone, email, SSN, MRN or full dates of birth in any table (`test_generator.py` asserts the headers) |
| Synthetic / tokenised patient key | `P000001`-style IDs. In production: HMAC-SHA256 of the MRN with a key held in a secrets manager, applied before landing |
| Age, not date of birth | `birth_year` only; Tableau shows `[Age Band]`, never exact age |
| Dates kept at day grain | Needed for LOS and readmission windows; restricted to `hc_operations` (analyst audience) |
| Provider anonymity | `PR001`-style provider IDs, no names (provider-level dashboards are out of scope) |
| Free text excluded | No clinical notes or complaint text is ingested |

## 2. De-identification tiers

| Tier | Contents | Audience |
|---|---|---|
| Limited / PHI-minimised (`hc_operations`) | Row-level encounters with synthetic keys and dates | Named analysts with a documented need; access reviewed quarterly |
| Aggregated + suppressed (`hc_quality_published`) | `rpt_*` views, no row-level data, small cells suppressed | Executives, managers, email subscriptions |
| External release (not in scope) | Would need HIPAA Safe Harbor removal of the 18 identifiers or an Expert Determination | — |

## 3. Small-cell suppression

- Rule: any patient count from 1 to 10 is replaced by NULL in `rpt_*`; a rate is NULL if its numerator or
  denominator is suppressed (`sql/03_kpi_views.sql`). This follows the common "no cells of 1–10" convention used
  for public health-care statistics.
- Enforced three times: in SQL, by the DQ gate (DQ05, DQ06 — BLOCK), and by a Tableau defence-in-depth calc
  (`[Index Stays (suppressed)]`).
- Demo result: 22 of 104 unit-quarter readmission cells, 80 of 984 DRG-facility-month LOS cells and 113 of 310
  unit-month satisfaction cells are suppressed.
- Known gap (roadmap): **complementary suppression** — a suppressed cell can sometimes be recovered from a row
  total; totals are currently computed from the same suppressed views, but a formal secondary-suppression pass is
  not implemented.

## 4. Access control and row-level security

| Layer | Control |
|---|---|
| Identity | Tableau Cloud SSO via the organisation's IdP (SAML/OIDC) with MFA; SCIM provisioning of groups |
| Warehouse | Schemas per layer; the BI service account can read only `core`/`rpt`; engineers own `raw` |
| Tableau RLS | Entitlement table by facility (and optionally unit) applied as a data policy or data-source filter — see [`../tableau/data_source.md`](../tableau/data_source.md) |
| Tableau permissions | Prod project locked; viewers denied "View underlying data", "Download full data", "Web edit" |
| Least privilege | Facility managers see only their facility; network executives via `HC_Network_All_Facilities` group |

## 5. Audit

- Warehouse: query history retained (e.g. 1 year), alerts on bulk exports from `core`.
- Tableau Cloud: Activity Log / Admin Insights (who viewed, exported, changed permissions), reviewed monthly.
- Pipeline: every run writes `dq_results` and the metrics JSON with an as-of date; extract refreshes are logged
  with the run ID that triggered them.
- Entitlement changes go through a ticket and are versioned (entitlement table is source-controlled data).

## 6. Data protection

- Encryption in transit (TLS 1.2+) and at rest (provider-managed keys or customer-managed keys where required).
- No PHI in logs, test fixtures or screenshots; this repo's fixtures and mockups are synthetic.
- Subscriptions and alerts only on suppressed views; email attachments therefore contain aggregates only.
- Retention: raw extracts kept for the reprocessing window only (e.g. 30 days), then deleted.
- Backups follow the warehouse's point-in-time recovery; extracts can be rebuilt from the warehouse.

## 7. Model-specific safeguards

- The readmission score is decision support for discharge planning, not a diagnosis; it is shown with its AUC and
  calibration, and the outreach list is reviewed by case managers.
- Features exclude race/ethnicity; subgroup performance (age band, payer type, facility) must be reviewed before use.
- Scores live in the restricted source only.
