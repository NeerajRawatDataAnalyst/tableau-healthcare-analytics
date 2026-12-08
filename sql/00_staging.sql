-- =====================================================================================
-- 00_staging.sql  —  raw_* (all VARCHAR, loaded as-is) -> typed stg_* views + quarantine
-- Engine: DuckDB locally. Portable SQL except where noted (TRY_CAST -> TRY_CONVERT / SAFE_CAST).
-- Requires table cfg(as_of_date DATE, period_start DATE) created by the runner.
-- =====================================================================================

CREATE OR REPLACE VIEW stg_facilities AS
SELECT TRIM(facility_id) AS facility_id, TRIM(facility_name) AS facility_name, TRIM(setting) AS setting,
       TRY_CAST(or_rooms AS INTEGER) AS or_rooms, TRY_CAST(staffed_beds AS INTEGER) AS staffed_beds
FROM raw_facilities;

CREATE OR REPLACE VIEW stg_departments AS
SELECT TRIM(dept_id) AS dept_id, TRIM(facility_id) AS facility_id, TRIM(unit_code) AS unit_code,
       TRIM(unit_name) AS unit_name, TRY_CAST(staffed_beds AS INTEGER) AS staffed_beds,
       TRY_CAST(is_inpatient_unit AS INTEGER) = 1 AS is_inpatient_unit
FROM raw_departments;

CREATE OR REPLACE VIEW stg_payers AS
SELECT TRIM(payer_id) AS payer_id, TRIM(payer_name) AS payer_name, TRIM(payer_type) AS payer_type
FROM raw_payers;

CREATE OR REPLACE VIEW stg_diagnosis_groups AS
SELECT TRIM(drg_group_id) AS drg_group_id, TRIM(drg_group_name) AS drg_group_name, TRIM(setting) AS setting,
       TRY_CAST(expected_los_days AS DOUBLE) AS expected_los_days,
       TRY_CAST(relative_weight AS DOUBLE) AS relative_weight,
       TRY_CAST(is_surgical AS INTEGER) = 1 AS is_surgical
FROM raw_diagnosis_groups;

CREATE OR REPLACE VIEW stg_providers AS
SELECT TRIM(provider_id) AS provider_id, TRIM(facility_id) AS facility_id, TRIM(dept_id) AS dept_id,
       TRIM(specialty) AS specialty, TRIM(provider_type) AS provider_type
FROM raw_providers;

CREATE OR REPLACE VIEW stg_denial_reasons AS
SELECT TRIM(denial_reason_code) AS denial_reason_code, TRIM(denial_reason) AS denial_reason,
       TRIM(denial_category) AS denial_category
FROM raw_denial_reasons;

-- PHI minimisation: only birth year, sex and a chronic-condition count reach the warehouse.
CREATE OR REPLACE VIEW stg_patients AS
SELECT TRIM(patient_id) AS patient_id, TRY_CAST(birth_year AS INTEGER) AS birth_year, UPPER(TRIM(sex)) AS sex,
       TRY_CAST(chronic_conditions AS INTEGER) AS chronic_conditions, TRIM(home_facility_id) AS home_facility_id
FROM raw_patients;

CREATE OR REPLACE VIEW stg_encounters_typed AS
SELECT TRIM(encounter_id) AS encounter_id, TRIM(patient_id) AS patient_id, TRIM(facility_id) AS facility_id,
       TRIM(dept_id) AS dept_id, UPPER(TRIM(encounter_type)) AS encounter_type,
       TRY_CAST(NULLIF(TRIM(admit_date), '') AS DATE) AS admit_date,
       TRY_CAST(NULLIF(TRIM(discharge_date), '') AS DATE) AS discharge_date,
       TRIM(drg_group_id) AS drg_group_id, TRIM(payer_id) AS payer_id,
       NULLIF(TRIM(attending_provider_id), '') AS attending_provider_id,
       UPPER(NULLIF(TRIM(admit_source), '')) AS admit_source,
       UPPER(NULLIF(TRIM(discharge_disposition), '')) AS discharge_disposition
FROM raw_encounters;

CREATE OR REPLACE VIEW quarantine_encounters AS
SELECT *, CASE WHEN admit_date IS NULL THEN 'missing_admit_date'
               ELSE 'discharge_before_admit' END AS quarantine_reason
FROM stg_encounters_typed
WHERE admit_date IS NULL OR discharge_date < admit_date;

CREATE OR REPLACE VIEW stg_encounters AS
SELECT * FROM stg_encounters_typed
WHERE admit_date IS NOT NULL AND (discharge_date IS NULL OR discharge_date >= admit_date);

CREATE OR REPLACE VIEW stg_ed_visits AS
SELECT TRIM(ed_visit_id) AS ed_visit_id, TRIM(patient_id) AS patient_id, TRIM(facility_id) AS facility_id,
       TRY_CAST(arrival_ts AS TIMESTAMP) AS arrival_ts, TRY_CAST(acuity_esi AS INTEGER) AS acuity_esi,
       TRY_CAST(NULLIF(TRIM(door_to_provider_min), '') AS INTEGER) AS door_to_provider_min,
       TRY_CAST(ed_los_min AS INTEGER) AS ed_los_min, UPPER(TRIM(ed_disposition)) AS ed_disposition,
       NULLIF(TRIM(admitted_encounter_id), '') AS admitted_encounter_id, TRIM(payer_id) AS payer_id
FROM raw_ed_visits;

CREATE OR REPLACE VIEW stg_claims_typed AS
SELECT TRIM(claim_id) AS claim_id, TRIM(encounter_id) AS encounter_id, TRIM(payer_id) AS payer_id,
       TRY_CAST(submit_date AS DATE) AS submit_date,
       TRY_CAST(NULLIF(TRIM(adjudication_date), '') AS DATE) AS adjudication_date,
       TRY_CAST(NULLIF(TRIM(closed_date), '') AS DATE) AS closed_date,
       TRY_CAST(billed_amount AS DECIMAL(14, 2)) AS billed_amount,
       TRY_CAST(allowed_amount AS DECIMAL(14, 2)) AS allowed_amount,
       TRY_CAST(paid_amount AS DECIMAL(14, 2)) AS paid_amount,
       UPPER(TRIM(claim_status)) AS claim_status,
       TRY_CAST(initial_denial_flag AS INTEGER) AS initial_denial_flag,
       NULLIF(TRIM(denial_reason_code), '') AS denial_reason_code
FROM raw_claims;

-- Claims must reference a valid (non-quarantined) encounter.
CREATE OR REPLACE VIEW quarantine_claims AS
SELECT c.*, CASE WHEN q.encounter_id IS NOT NULL THEN 'encounter_quarantined'
                 ELSE 'orphan_encounter' END AS quarantine_reason
FROM stg_claims_typed c
LEFT JOIN stg_encounters e ON e.encounter_id = c.encounter_id
LEFT JOIN quarantine_encounters q ON q.encounter_id = c.encounter_id
WHERE e.encounter_id IS NULL;

CREATE OR REPLACE VIEW stg_claims AS
SELECT c.* FROM stg_claims_typed c
WHERE EXISTS (SELECT 1 FROM stg_encounters e WHERE e.encounter_id = c.encounter_id);

CREATE OR REPLACE VIEW stg_or_cases AS
SELECT TRIM(or_case_id) AS or_case_id, TRIM(encounter_id) AS encounter_id, TRIM(facility_id) AS facility_id,
       TRIM(room_id) AS room_id, TRY_CAST(case_date AS DATE) AS case_date,
       TRIM(procedure_group_id) AS procedure_group_id,
       TRY_CAST(scheduled_minutes AS INTEGER) AS scheduled_minutes,
       TRY_CAST(in_room_minutes AS INTEGER) AS in_room_minutes,
       TRY_CAST(start_delay_min AS INTEGER) AS start_delay_min
FROM raw_or_cases;

CREATE OR REPLACE VIEW stg_surveys AS
SELECT TRIM(survey_id) AS survey_id, TRIM(encounter_id) AS encounter_id,
       TRY_CAST(response_date AS DATE) AS response_date,
       TRY_CAST(overall_rating_0_10 AS INTEGER) AS overall_rating_0_10,
       TRY_CAST(would_recommend AS INTEGER) AS would_recommend
FROM raw_surveys;

CREATE OR REPLACE VIEW stg_security_entitlements AS
SELECT TRIM(username) AS username, TRIM(facility_id) AS facility_id, TRIM(role) AS role
FROM raw_security_entitlements;
