-- =====================================================================================
-- 01_dimensions.sql  —  conformed dimensions of the star schema
-- DuckDB-specific: generate_series / strftime / isodow (ANSI equivalents: calendar table,
-- recursive CTE, TO_CHAR, EXTRACT(ISODOW)).
-- =====================================================================================

CREATE OR REPLACE TABLE dim_date AS
WITH bounds AS (
    SELECT LEAST((SELECT MIN(admit_date) FROM stg_encounters), (SELECT period_start FROM cfg)) AS d0,
           (SELECT as_of_date FROM cfg) AS d1
)
SELECT CAST(strftime(d, '%Y%m%d') AS INTEGER)              AS date_key,
       CAST(d AS DATE)                                       AS date,
       year(d)                                               AS year,
       quarter(d)                                            AS quarter,
       month(d)                                              AS month,
       CAST(date_trunc('month', d) AS DATE)                  AS month_start,
       strftime(d, '%Y-%m')                                  AS year_month,
       year(d) || '-Q' || quarter(d)                         AS year_quarter,
       isodow(d)                                             AS iso_day_of_week,
       isodow(d) >= 6                                        AS is_weekend,
       CASE WHEN month(d) IN (12, 1, 2) THEN 'Winter' WHEN month(d) IN (3, 4, 5) THEN 'Spring'
            WHEN month(d) IN (6, 7, 8) THEN 'Summer' ELSE 'Autumn' END AS season,
       d >= (SELECT period_start FROM cfg)                   AS in_reporting_period
FROM bounds, generate_series(bounds.d0, bounds.d1, INTERVAL 1 DAY) AS g(d);

CREATE OR REPLACE TABLE dim_facility AS
SELECT facility_id, facility_name, setting, or_rooms, staffed_beds FROM stg_facilities;

CREATE OR REPLACE TABLE dim_department AS
SELECT d.dept_id, d.facility_id, f.facility_name, d.unit_code, d.unit_name,
       d.facility_id || ' ' || d.unit_name AS dept_label, d.staffed_beds, d.is_inpatient_unit
FROM stg_departments d JOIN stg_facilities f USING (facility_id);

CREATE OR REPLACE TABLE dim_payer AS SELECT payer_id, payer_name, payer_type FROM stg_payers;

CREATE OR REPLACE TABLE dim_diagnosis_group AS
SELECT drg_group_id, drg_group_name, setting, expected_los_days, relative_weight, is_surgical
FROM stg_diagnosis_groups;

CREATE OR REPLACE TABLE dim_provider AS
SELECT provider_id, facility_id, dept_id, specialty, provider_type FROM stg_providers;

CREATE OR REPLACE TABLE dim_denial_reason AS SELECT * FROM stg_denial_reasons;

-- De-identified patient dimension: no names, no full DOB, no address.
CREATE OR REPLACE TABLE dim_patient AS
SELECT patient_id, birth_year, sex, chronic_conditions, home_facility_id FROM stg_patients;

-- Entitlement table for row-level security (Tableau user filter / data-source filter on USERNAME()).
CREATE OR REPLACE TABLE dim_security_entitlement AS
SELECT e.username, f.facility_id, e.role
FROM stg_security_entitlements e
JOIN dim_facility f ON e.facility_id = f.facility_id OR e.facility_id = 'ALL';
