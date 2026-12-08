-- =====================================================================================
-- 02_facts.sql  —  fact tables
--   fact_encounter : 1 row per encounter (IP, OP, ED visit)
--   fact_bed_day   : 1 row per inpatient encounter per occupied midnight (census grain)
--   fact_ed_visit  : 1 row per ED arrival
--   fact_claim     : 1 row per claim (IP and OP, ED charges for admitted patients roll into the IP claim)
--   fact_or_case   : 1 row per operating-room case
--   fact_survey    : 1 row per patient-experience survey response
-- DuckDB-specific: date_diff('day', a, b) (ANSI: b - a / DATEDIFF(day, a, b)).
-- =====================================================================================

CREATE OR REPLACE TABLE fact_encounter AS
SELECT e.encounter_id,
       e.encounter_type,
       e.patient_id,
       e.facility_id,
       e.dept_id,
       e.admit_date,
       e.discharge_date,
       CAST(strftime(e.admit_date, '%Y%m%d') AS INTEGER)            AS admit_date_key,
       e.drg_group_id,
       e.payer_id,
       e.attending_provider_id                                        AS provider_id,
       e.admit_source,
       e.discharge_disposition,
       e.discharge_date IS NOT NULL                                   AS is_discharged,
       -- LOS in midnights, open (in-house) stays have no LOS yet.
       CASE WHEN e.encounter_type = 'IP' AND e.discharge_date IS NOT NULL
            THEN date_diff('day', e.admit_date, e.discharge_date) END AS los_days,
       CASE WHEN e.encounter_type = 'IP' THEN g.expected_los_days END AS expected_los_days,
       year(e.admit_date) - p.birth_year                              AS age_at_admit
FROM stg_encounters e
LEFT JOIN dim_diagnosis_group g ON g.drg_group_id = e.drg_group_id
LEFT JOIN dim_patient p ON p.patient_id = e.patient_id
UNION ALL
SELECT v.ed_visit_id, 'ED', v.patient_id, v.facility_id, v.facility_id || '-ED',
       CAST(v.arrival_ts AS DATE), CAST(v.arrival_ts + v.ed_los_min * INTERVAL 1 MINUTE AS DATE),
       CAST(strftime(v.arrival_ts, '%Y%m%d') AS INTEGER),
       NULL, v.payer_id, NULL, 'WALK-IN', v.ed_disposition, TRUE, NULL, NULL,
       year(v.arrival_ts) - p.birth_year
FROM stg_ed_visits v
LEFT JOIN dim_patient p ON p.patient_id = v.patient_id;

CREATE OR REPLACE TABLE fact_bed_day AS
SELECT e.encounter_id, e.patient_id, e.facility_id, e.dept_id, e.drg_group_id, e.payer_id,
       d.date AS census_date, d.date_key AS census_date_key
FROM fact_encounter e
JOIN dim_date d
  ON d.date >= e.admit_date
 AND d.date <  COALESCE(e.discharge_date, (SELECT as_of_date FROM cfg) + 1)   -- open stays occupy through as-of
WHERE e.encounter_type = 'IP';

CREATE OR REPLACE TABLE fact_ed_visit AS
SELECT v.ed_visit_id, v.patient_id, v.facility_id, v.facility_id || '-ED' AS dept_id, v.payer_id,
       v.arrival_ts, CAST(v.arrival_ts AS DATE) AS arrival_date, hour(v.arrival_ts) AS arrival_hour,
       CAST(strftime(v.arrival_ts, '%Y%m%d') AS INTEGER) AS arrival_date_key,
       v.acuity_esi, v.door_to_provider_min, v.ed_los_min, v.ed_disposition, v.admitted_encounter_id,
       v.ed_disposition = 'LWBS' AS is_lwbs,
       v.ed_disposition = 'ADM'  AS is_admitted
FROM stg_ed_visits v;

CREATE OR REPLACE TABLE fact_claim AS
SELECT c.claim_id, c.encounter_id, e.encounter_type, e.facility_id, e.dept_id, c.payer_id,
       c.submit_date, c.adjudication_date, c.closed_date,
       c.billed_amount, c.allowed_amount, c.paid_amount, c.claim_status,
       c.initial_denial_flag, c.denial_reason_code,
       c.adjudication_date IS NOT NULL AS is_adjudicated
FROM stg_claims c
JOIN fact_encounter e ON e.encounter_id = c.encounter_id;

CREATE OR REPLACE TABLE fact_or_case AS
SELECT o.*, isodow(o.case_date) <= 5 AS is_weekday FROM stg_or_cases o;

CREATE OR REPLACE TABLE fact_survey AS
SELECT s.survey_id, s.encounter_id, e.facility_id, e.dept_id, s.response_date,
       s.overall_rating_0_10, s.overall_rating_0_10 >= 9 AS is_top_box, s.would_recommend
FROM stg_surveys s
JOIN fact_encounter e ON e.encounter_id = s.encounter_id;
