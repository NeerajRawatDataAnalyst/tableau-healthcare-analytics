# Architecture Views

Six views of the same design: business, solution, data, ETL, analytics, security. The platform is
cloud-neutral: any SQL warehouse that runs the `sql/` layers (Snowflake, BigQuery, Redshift, Azure SQL / Synapse,
Postgres) plus a scheduled Python job and Tableau Cloud. Locally, DuckDB stands in for the warehouse.

## 1. Business architecture

```mermaid
flowchart LR
    subgraph Stakeholders
        EX["Network executives"]
        OPS["Capacity & patient-flow leads"]
        QUAL["Quality & case management"]
        RCM["Revenue-cycle team"]
    end
    subgraph Questions
        Q1["Are we full, and when will we be?"]
        Q2["Which units keep patients longer than expected?"]
        Q3["Who is likely to be readmitted?"]
        Q4["Which payers deny, why, and what is stuck in A/R?"]
    end
    subgraph Decisions
        D1["Surge staffing and elective scheduling"]
        D2["Discharge-planning focus by unit"]
        D3["Transitional-care outreach list"]
        D4["Prior-auth and payer escalation"]
    end
    EX --> Q1
    OPS --> Q1
    QUAL --> Q2
    QUAL --> Q3
    RCM --> Q4
    Q1 --> D1
    Q2 --> D2
    Q3 --> D3
    Q4 --> D4
```

## 2. Solution architecture

```mermaid
flowchart LR
    subgraph Sources["Source systems (synthetic extracts in this repo)"]
        ADT["EHR / ADT encounters"]
        EDIS["ED tracking board"]
        ORS["OR scheduling"]
        BILL["Billing & 835 remittance"]
        SURV["Patient-experience vendor"]
    end
    LAND["Landing zone (object storage, CSV/Parquet)"]
    subgraph WH["Cloud SQL warehouse (DuckDB locally)"]
        RAW["raw_* (as delivered)"]
        STG["stg_* + quarantine"]
        STAR["Star schema: dims + facts"]
        KPI["vw_* KPI views"]
        RPT["rpt_* suppressed views"]
        DQ["dq_results gate"]
    end
    PY["Python job: readmission model + census forecast"]
    subgraph TC["Tableau Cloud"]
        PDS["Certified published data sources (extracts)"]
        WB["Workbook: 5 dashboards"]
        SUB["Subscriptions, alerts"]
    end
    ADT --> LAND
    EDIS --> LAND
    ORS --> LAND
    BILL --> LAND
    SURV --> LAND
    LAND --> RAW --> STG --> STAR --> KPI --> RPT
    STAR --> DQ
    RPT --> DQ
    KPI --> PY
    PY --> STAR
    DQ -- "pass: trigger extract refresh" --> PDS
    RPT --> PDS
    KPI --> PDS
    PDS --> WB --> SUB
```

## 3. Data architecture (star schema)

```mermaid
flowchart TB
    DD["dim_date"]
    DF["dim_facility"]
    DE["dim_department (unit, staffed beds)"]
    DP["dim_payer"]
    DG["dim_diagnosis_group (DRG-like, expected LOS)"]
    DR["dim_provider (synthetic)"]
    DPT["dim_patient (de-identified)"]
    FE["fact_encounter (IP / OP / ED)"]
    FB["fact_bed_day (midnight census)"]
    FV["fact_ed_visit"]
    FC["fact_claim"]
    FO["fact_or_case"]
    FS["fact_survey"]
    FE --- DD
    FE --- DF
    FE --- DE
    FE --- DP
    FE --- DG
    FE --- DR
    FE --- DPT
    FB --- DD
    FB --- DE
    FV --- DD
    FV --- DF
    FC --- FE
    FC --- DP
    FO --- FE
    FS --- FE
```

| Layer | Objects | Rule |
|---|---|---|
| Raw | `raw_*` (13 tables, all VARCHAR) | Exactly as delivered; never edited |
| Staging | `stg_*`, `quarantine_encounters`, `quarantine_claims` | Typing, trimming, reject rules with reasons |
| Core | 7 dimensions, 6 facts | Conformed keys; additive measures only |
| Semantic | `vw_*` | Governed KPI logic (readmission index rules, LOS, census, A/R) |
| Reporting | `rpt_*` | Small-cell suppression; the only layer for broad audiences |

## 4. ETL / ELT flow

```mermaid
flowchart LR
    A["Extract: nightly files to landing"] --> B["Load raw_* (all VARCHAR)"]
    B --> C["00_staging.sql: type, trim, quarantine"]
    C --> D["01_dimensions.sql"]
    D --> E["02_facts.sql (bed-day expansion)"]
    E --> F["03_kpi_views.sql (vw_* and rpt_*)"]
    F --> G["04_dq_checks.sql"]
    G --> H{"All BLOCK checks pass?"}
    H -- "yes" --> I["Python: model scoring + forecast"]
    I --> J["Trigger Tableau extract refresh (REST API)"]
    H -- "no" --> K["Stop, alert data owner, keep last good extract"]
```

## 5. Analytics architecture

```mermaid
flowchart LR
    KPI["vw_* KPI views"] --> OPS["hc_operations (restricted)"]
    RPT["rpt_* suppressed views"] --> PUB["hc_quality_published"]
    ML["Model + forecast tables"] --> PUB
    OPS --> D1["Capacity & Flow"]
    OPS --> D2["LOS & Readmissions (analyst detail)"]
    PUB --> D0["Executive Overview"]
    PUB --> D3["Revenue Cycle"]
    PUB --> D4["Forecast & Risk"]
    D0 --> S["Subscriptions / data-driven alerts / Pulse"]
```

## 6. Security architecture

```mermaid
flowchart TB
    subgraph Ingest
        S1["Source extracts: minimum necessary columns"]
        S2["Tokenise MRN to synthetic patient key (HMAC, key in secrets manager)"]
    end
    subgraph Warehouse
        W1["Encrypted at rest and in transit"]
        W2["Role-based schemas: raw (engineers), core (analysts), rpt (BI service account)"]
        W3["Query audit log retained"]
    end
    subgraph Tableau["Tableau Cloud"]
        T1["SSO + MFA via identity provider"]
        T2["RLS: entitlement table / data policy by facility and unit"]
        T3["rpt_* only for broad audiences; no underlying-data download"]
        T4["Activity log / Admin Insights audit"]
    end
    S1 --> S2 --> W1 --> W2 --> T2
    W2 --> W3
    T1 --> T2 --> T3 --> T4
```

Design, not a compliance certification: see [`../docs/security.md`](../docs/security.md).
