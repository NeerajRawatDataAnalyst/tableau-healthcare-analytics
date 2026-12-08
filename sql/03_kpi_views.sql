-- =====================================================================================
-- 03_kpi_views.sql  —  governed KPI views (vw_*) and small-cell-suppressed reporting views (rpt_*)
-- Tableau connects to rpt_* (published data source), vw_* are for analysts with PHI-safe access.
-- Ratios are always ratio-of-sums (never averages of row-level ratios).
-- DuckDB-specific: quantile_cont / median, last_day, date + integer (ANSI: PERCENTILE_CONT ... WITHIN
-- GROUP, EOMONTH / LAST_DAY, DATEADD).
-- =====================================================================================

CREATE OR REPLACE VIEW vw_ip_stays AS
SELECT * FROM fact_encounter WHERE encounter_type = 'IP';

-- ---------- 30-day all-cause unplanned readmission (network level) ----------
-- Index admission rules:
--   * inpatient stay with a discharge date inside the reporting period
--   * discharged alive, not against medical advice (AMA), not transferred to another acute hospital (TRA)
--   * discharge at least 30 days before the as-of date (complete follow-up window)
-- Readmission rules:
--   * any later inpatient admission of the same patient at any network facility
--   * admit date between the index discharge date and discharge date + 30 days (inclusive)
--   * planned admissions (admit_source = 'ELECTIVE') are excluded
--   * an index counts at most once, a readmission can itself be an index stay
CREATE OR REPLACE VIEW vw_readmission_index AS
WITH idx AS (
    SELECT s.*
    FROM vw_ip_stays s, cfg
    WHERE s.discharge_date IS NOT NULL
      AND s.discharge_date >= cfg.period_start
      AND s.discharge_date <= cfg.as_of_date - 30
      AND s.discharge_disposition NOT IN ('EXP', 'AMA', 'TRA')
),
candidates AS (
    SELECT i.encounter_id AS index_encounter_id,
           r.encounter_id AS readmit_encounter_id,
           r.admit_date   AS readmit_date,
           date_diff('day', i.discharge_date, r.admit_date) AS days_to_readmit,
           ROW_NUMBER() OVER (PARTITION BY i.encounter_id ORDER BY r.admit_date, r.encounter_id) AS rn
    FROM idx i
    JOIN vw_ip_stays r
      ON r.patient_id = i.patient_id
     AND r.encounter_id <> i.encounter_id
     AND r.admit_date >= i.discharge_date
     AND r.admit_date <= i.discharge_date + 30
     AND COALESCE(r.admit_source, '') <> 'ELECTIVE'
)
SELECT i.*,
       c.readmit_encounter_id,
       c.readmit_date,
       c.days_to_readmit,
       CASE WHEN c.readmit_encounter_id IS NULL THEN 0 ELSE 1 END AS readmit_30d
FROM idx i
LEFT JOIN candidates c ON c.index_encounter_id = i.encounter_id AND c.rn = 1;

-- Model features: only information known at discharge of the index stay (no leakage).
CREATE OR REPLACE VIEW vw_readmission_features AS
WITH prior_ip AS (
    SELECT i.encounter_id, COUNT(s.encounter_id) AS prior_ip_12m
    FROM vw_readmission_index i
    LEFT JOIN vw_ip_stays s
      ON s.patient_id = i.patient_id AND s.admit_date < i.admit_date AND s.admit_date >= i.admit_date - 365
    GROUP BY i.encounter_id
),
prior_ed AS (
    SELECT i.encounter_id, COUNT(v.ed_visit_id) AS ed_visits_6m
    FROM vw_readmission_index i
    LEFT JOIN fact_ed_visit v
      ON v.patient_id = i.patient_id AND v.arrival_date < i.admit_date AND v.arrival_date >= i.admit_date - 182
    GROUP BY i.encounter_id
)
SELECT i.encounter_id, i.facility_id, i.dept_id, i.discharge_date, i.readmit_30d,
       i.age_at_admit, p.sex, p.chronic_conditions, i.los_days,
       i.los_days / NULLIF(i.expected_los_days, 0) AS los_oe,
       i.drg_group_id, i.discharge_disposition, i.admit_source, py.payer_type, i.payer_id,
       pi.prior_ip_12m, pe.ed_visits_6m
FROM vw_readmission_index i
JOIN dim_patient p USING (patient_id)
JOIN dim_payer py USING (payer_id)
JOIN prior_ip pi USING (encounter_id)
JOIN prior_ed pe USING (encounter_id);

-- ---------- Length of stay vs expected ----------
CREATE OR REPLACE VIEW vw_los_monthly AS
SELECT e.facility_id, e.dept_id, e.drg_group_id,
       CAST(date_trunc('month', e.discharge_date) AS DATE) AS month_start,
       COUNT(*)                                  AS discharges,
       SUM(e.los_days)                           AS los_days,
       SUM(e.expected_los_days)                  AS expected_los_days,
       SUM(e.los_days) * 1.0 / COUNT(*)          AS alos,
       SUM(e.los_days) / SUM(e.expected_los_days) AS los_oe_ratio
FROM vw_ip_stays e, cfg
WHERE e.discharge_date BETWEEN cfg.period_start AND cfg.as_of_date
GROUP BY ALL;

-- ---------- Bed census & occupancy (midnight census) ----------
CREATE OR REPLACE VIEW vw_census_daily AS
SELECT d.date AS census_date, dep.facility_id, dep.dept_id, dep.unit_name, dep.staffed_beds,
       COUNT(b.encounter_id)                         AS midnight_census,
       COUNT(b.encounter_id) * 1.0 / dep.staffed_beds AS occupancy_rate
FROM dim_date d
CROSS JOIN dim_department dep
LEFT JOIN fact_bed_day b ON b.census_date = d.date AND b.dept_id = dep.dept_id
WHERE dep.is_inpatient_unit AND d.in_reporting_period
GROUP BY d.date, dep.facility_id, dep.dept_id, dep.unit_name, dep.staffed_beds;

CREATE OR REPLACE VIEW vw_census_network_daily AS
SELECT census_date, SUM(midnight_census) AS midnight_census, SUM(staffed_beds) AS staffed_beds,
       SUM(midnight_census) * 1.0 / SUM(staffed_beds) AS occupancy_rate
FROM vw_census_daily GROUP BY census_date;

CREATE OR REPLACE VIEW vw_census_monthly AS
SELECT facility_id, dept_id, CAST(date_trunc('month', census_date) AS DATE) AS month_start,
       AVG(midnight_census) AS avg_daily_census, MAX(midnight_census) AS peak_census,
       SUM(midnight_census) * 1.0 / SUM(staffed_beds) AS occupancy_rate,
       SUM(CASE WHEN occupancy_rate > 0.95 THEN 1 ELSE 0 END) AS days_over_95pct
FROM vw_census_daily GROUP BY ALL;

-- ---------- Emergency department ----------
CREATE OR REPLACE VIEW vw_ed_monthly AS
SELECT facility_id, CAST(date_trunc('month', arrival_date) AS DATE) AS month_start,
       COUNT(*)                                             AS ed_visits,
       median(door_to_provider_min)                         AS median_door_to_provider_min,
       quantile_cont(door_to_provider_min, 0.9)             AS p90_door_to_provider_min,
       SUM(CASE WHEN is_lwbs THEN 1 ELSE 0 END)             AS lwbs_visits,
       AVG(CASE WHEN is_lwbs THEN 1.0 ELSE 0.0 END)         AS lwbs_rate,
       AVG(CASE WHEN is_admitted THEN 1.0 ELSE 0.0 END)     AS admit_rate,
       median(ed_los_min)                                   AS median_ed_los_min
FROM fact_ed_visit GROUP BY ALL;

-- ---------- Operating rooms (weekday block time: rooms x 600 min) ----------
CREATE OR REPLACE VIEW vw_or_utilization_monthly AS
WITH avail AS (
    SELECT f.facility_id, d.month_start, f.or_rooms * 600 * COUNT(*) AS available_minutes
    FROM dim_facility f CROSS JOIN dim_date d
    WHERE NOT d.is_weekend AND d.in_reporting_period
    GROUP BY f.facility_id, d.month_start, f.or_rooms
),
used AS (
    SELECT facility_id, CAST(date_trunc('month', case_date) AS DATE) AS month_start,
           COUNT(*) AS cases, SUM(in_room_minutes) AS in_room_minutes,
           AVG(CASE WHEN start_delay_min <= 15 THEN 1.0 ELSE 0.0 END) AS on_time_start_rate
    FROM fact_or_case WHERE is_weekday GROUP BY ALL
)
SELECT a.facility_id, a.month_start, COALESCE(u.cases, 0) AS cases, a.available_minutes,
       COALESCE(u.in_room_minutes, 0) AS in_room_minutes,
       COALESCE(u.in_room_minutes, 0) * 1.0 / a.available_minutes AS or_utilization,
       u.on_time_start_rate
FROM avail a LEFT JOIN used u USING (facility_id, month_start);

-- ---------- Revenue cycle ----------
CREATE OR REPLACE VIEW vw_claims_payer_monthly AS
SELECT c.payer_id, p.payer_name, c.facility_id, CAST(date_trunc('month', c.submit_date) AS DATE) AS month_start,
       COUNT(*)                                                            AS claims,
       SUM(c.billed_amount)                                                AS billed_amount,
       SUM(c.allowed_amount)                                               AS allowed_amount,
       SUM(c.paid_amount)                                                  AS paid_amount,
       SUM(CASE WHEN c.is_adjudicated THEN 1 ELSE 0 END)                   AS adjudicated_claims,
       SUM(c.initial_denial_flag)                                          AS initially_denied_claims,
       SUM(CASE WHEN c.initial_denial_flag = 1 THEN c.allowed_amount ELSE 0 END) AS denied_allowed_amount
FROM fact_claim c JOIN dim_payer p USING (payer_id)
GROUP BY ALL;

CREATE OR REPLACE VIEW vw_denial_reasons AS
SELECT c.payer_id, c.denial_reason_code, r.denial_reason, r.denial_category,
       COUNT(*) AS denied_claims, SUM(c.allowed_amount) AS denied_allowed_amount
FROM fact_claim c JOIN dim_denial_reason r USING (denial_reason_code)
WHERE c.initial_denial_flag = 1
GROUP BY ALL;

-- Days in A/R at each month end (and the as-of date):
--   open A/R (expected net = allowed) / average daily net revenue of the trailing 90 days (by submit date)
CREATE OR REPLACE VIEW vw_ar_days AS
WITH ends AS (
    SELECT DISTINCT CASE WHEN last_day(d.date) > cfg.as_of_date THEN cfg.as_of_date ELSE last_day(d.date) END AS as_of
    FROM dim_date d, cfg
    WHERE d.date >= cfg.period_start + 90
),
payers AS (SELECT payer_id FROM dim_payer)
SELECT e.as_of, p.payer_id,
       SUM(CASE WHEN c.submit_date <= e.as_of AND (c.closed_date IS NULL OR c.closed_date > e.as_of)
                THEN c.allowed_amount ELSE 0 END) AS open_ar_amount,
       SUM(CASE WHEN c.submit_date > e.as_of - 90 AND c.submit_date <= e.as_of
                THEN c.allowed_amount ELSE 0 END) / 90.0 AS avg_daily_net_revenue,
       SUM(CASE WHEN c.submit_date <= e.as_of AND (c.closed_date IS NULL OR c.closed_date > e.as_of)
                THEN c.allowed_amount ELSE 0 END)
         / NULLIF(SUM(CASE WHEN c.submit_date > e.as_of - 90 AND c.submit_date <= e.as_of
                           THEN c.allowed_amount ELSE 0 END) / 90.0, 0) AS days_in_ar
FROM ends e CROSS JOIN payers p
LEFT JOIN fact_claim c ON c.payer_id = p.payer_id
GROUP BY e.as_of, p.payer_id;

-- ---------- Patient experience ----------
CREATE OR REPLACE VIEW vw_satisfaction_monthly AS
SELECT facility_id, dept_id, CAST(date_trunc('month', response_date) AS DATE) AS month_start,
       COUNT(*) AS responses, SUM(CASE WHEN is_top_box THEN 1 ELSE 0 END) AS top_box_responses,
       AVG(CASE WHEN is_top_box THEN 1.0 ELSE 0.0 END) AS top_box_rate,
       AVG(overall_rating_0_10) AS mean_rating
FROM fact_survey GROUP BY ALL;

-- ---------- Network monthly KPI table (executive page) ----------
CREATE OR REPLACE VIEW vw_kpi_network_monthly AS
WITH m AS (SELECT DISTINCT month_start FROM dim_date WHERE in_reporting_period),
adm AS (SELECT CAST(date_trunc('month', admit_date) AS DATE) AS month_start, COUNT(*) AS ip_admissions
        FROM vw_ip_stays GROUP BY 1),
los AS (SELECT month_start, SUM(discharges) AS discharges, SUM(los_days) * 1.0 / SUM(discharges) AS alos,
               SUM(los_days) / SUM(expected_los_days) AS los_oe_ratio FROM vw_los_monthly GROUP BY 1),
cen AS (SELECT CAST(date_trunc('month', census_date) AS DATE) AS month_start, AVG(midnight_census) AS avg_daily_census,
               SUM(midnight_census) * 1.0 / SUM(staffed_beds) AS occupancy_rate FROM vw_census_network_daily GROUP BY 1),
ed AS (SELECT CAST(date_trunc('month', arrival_date) AS DATE) AS month_start, COUNT(*) AS ed_visits,
              median(door_to_provider_min) AS median_door_to_provider_min,
              AVG(CASE WHEN is_lwbs THEN 1.0 ELSE 0.0 END) AS lwbs_rate FROM fact_ed_visit GROUP BY 1),
orx AS (SELECT month_start, SUM(in_room_minutes) * 1.0 / SUM(available_minutes) AS or_utilization
        FROM vw_or_utilization_monthly GROUP BY 1),
rd AS (SELECT CAST(date_trunc('month', discharge_date) AS DATE) AS month_start, COUNT(*) AS index_stays,
              SUM(readmit_30d) AS readmissions FROM vw_readmission_index GROUP BY 1),
sv AS (SELECT month_start, SUM(top_box_responses) * 1.0 / SUM(responses) AS top_box_rate FROM vw_satisfaction_monthly GROUP BY 1),
cl AS (SELECT month_start, SUM(initially_denied_claims) * 1.0 / NULLIF(SUM(adjudicated_claims), 0) AS initial_denial_rate,
              SUM(billed_amount) AS billed_amount, SUM(allowed_amount) AS allowed_amount, SUM(paid_amount) AS paid_amount
       FROM vw_claims_payer_monthly GROUP BY 1)
SELECT m.month_start, adm.ip_admissions, los.discharges, los.alos, los.los_oe_ratio, cen.avg_daily_census,
       cen.occupancy_rate, ed.ed_visits, ed.median_door_to_provider_min, ed.lwbs_rate, orx.or_utilization,
       rd.index_stays, rd.readmissions, rd.readmissions * 1.0 / rd.index_stays AS readmission_rate_30d,
       sv.top_box_rate, cl.initial_denial_rate, cl.billed_amount, cl.allowed_amount, cl.paid_amount
FROM m
LEFT JOIN adm USING (month_start) LEFT JOIN los USING (month_start) LEFT JOIN cen USING (month_start)
LEFT JOIN ed USING (month_start) LEFT JOIN orx USING (month_start) LEFT JOIN rd USING (month_start)
LEFT JOIN sv USING (month_start) LEFT JOIN cl USING (month_start)
ORDER BY m.month_start;

-- =====================================================================================
-- Reporting views with small-cell suppression (n < 11), the only views published to Tableau.
-- Rule: any patient count between 1 and 10 is replaced by NULL, a rate is NULL when its numerator or
-- denominator is suppressed. is_suppressed lets Tableau show "<11" instead of a blank.
-- (Complementary suppression of totals is on the roadmap, see docs/security.md.)
-- =====================================================================================

CREATE OR REPLACE VIEW rpt_readmission_unit_quarter AS
WITH base AS (
    SELECT i.facility_id, i.dept_id, d.year_quarter, COUNT(*) AS n_index, SUM(i.readmit_30d) AS n_readmit
    FROM vw_readmission_index i JOIN dim_date d ON d.date = i.discharge_date
    GROUP BY ALL
)
SELECT facility_id, dept_id, year_quarter,
       CASE WHEN n_index BETWEEN 1 AND 10 THEN NULL ELSE n_index END AS index_stays,
       CASE WHEN n_index BETWEEN 1 AND 10 OR n_readmit BETWEEN 1 AND 10 THEN NULL ELSE n_readmit END AS readmissions,
       CASE WHEN n_index BETWEEN 1 AND 10 OR n_readmit BETWEEN 1 AND 10 OR n_index = 0 THEN NULL
            ELSE n_readmit * 1.0 / n_index END AS readmission_rate,
       (n_index BETWEEN 1 AND 10 OR n_readmit BETWEEN 1 AND 10) AS is_suppressed
FROM base;

CREATE OR REPLACE VIEW rpt_readmission_drg_facility AS
WITH base AS (
    SELECT facility_id, drg_group_id, COUNT(*) AS n_index, SUM(readmit_30d) AS n_readmit
    FROM vw_readmission_index GROUP BY ALL
)
SELECT facility_id, drg_group_id,
       CASE WHEN n_index BETWEEN 1 AND 10 THEN NULL ELSE n_index END AS index_stays,
       CASE WHEN n_index BETWEEN 1 AND 10 OR n_readmit BETWEEN 1 AND 10 THEN NULL ELSE n_readmit END AS readmissions,
       CASE WHEN n_index BETWEEN 1 AND 10 OR n_readmit BETWEEN 1 AND 10 OR n_index = 0 THEN NULL
            ELSE n_readmit * 1.0 / n_index END AS readmission_rate,
       (n_index BETWEEN 1 AND 10 OR n_readmit BETWEEN 1 AND 10) AS is_suppressed
FROM base;

CREATE OR REPLACE VIEW rpt_los_drg_facility_month AS
SELECT facility_id, drg_group_id, month_start,
       CASE WHEN SUM(discharges) BETWEEN 1 AND 10 THEN NULL ELSE SUM(discharges) END AS discharges,
       CASE WHEN SUM(discharges) BETWEEN 1 AND 10 THEN NULL ELSE SUM(los_days) * 1.0 / SUM(discharges) END AS alos,
       CASE WHEN SUM(discharges) BETWEEN 1 AND 10 THEN NULL ELSE SUM(los_days) / SUM(expected_los_days) END AS los_oe_ratio,
       SUM(discharges) BETWEEN 1 AND 10 AS is_suppressed
FROM vw_los_monthly GROUP BY ALL;

CREATE OR REPLACE VIEW rpt_satisfaction_unit_month AS
SELECT facility_id, dept_id, month_start,
       CASE WHEN responses BETWEEN 1 AND 10 THEN NULL ELSE responses END AS responses,
       CASE WHEN responses BETWEEN 1 AND 10 THEN NULL ELSE top_box_rate END AS top_box_rate,
       responses BETWEEN 1 AND 10 AS is_suppressed
FROM vw_satisfaction_monthly;
