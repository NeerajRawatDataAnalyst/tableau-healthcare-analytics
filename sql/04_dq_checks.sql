-- =====================================================================================
-- 04_dq_checks.sql  —  data-quality gate. One row per check.
--   severity BLOCK : publish to Tableau is blocked if failed_rows > 0
--   severity WARN  : published, flagged on the monitoring page
--   severity INFO  : reported only (e.g. rows quarantined upstream)
-- =====================================================================================

CREATE OR REPLACE VIEW dq_results AS
WITH checks AS (
    SELECT 'DQ01' AS check_id, 'discharge_date >= admit_date (fact_encounter)' AS check_name, 'BLOCK' AS severity,
           (SELECT COUNT(*) FROM fact_encounter WHERE discharge_date < admit_date) AS failed_rows
    UNION ALL
    SELECT 'DQ02', 'census reconciliation: bed-days = sum of inpatient midnights', 'BLOCK',
           (SELECT ABS((SELECT COUNT(*) FROM fact_bed_day)
                     - (SELECT SUM(date_diff('day', admit_date, COALESCE(discharge_date, cfg.as_of_date + 1)))
                        FROM fact_encounter, cfg WHERE encounter_type = 'IP')))
    UNION ALL
    SELECT 'DQ03', 'census reconciliation: vw_census_daily = fact_bed_day (reporting period)', 'BLOCK',
           (SELECT ABS((SELECT SUM(midnight_census) FROM vw_census_daily)
                     - (SELECT COUNT(*) FROM fact_bed_day b JOIN dim_date d ON d.date = b.census_date
                        WHERE d.in_reporting_period)))
    UNION ALL
    SELECT 'DQ04', 'orphan claims in fact_claim (no matching encounter)', 'BLOCK',
           (SELECT COUNT(*) FROM fact_claim c LEFT JOIN fact_encounter e USING (encounter_id) WHERE e.encounter_id IS NULL)
    UNION ALL
    SELECT 'DQ05', 'small-cell suppression applied in rpt_* views (no counts 1-10 exposed)', 'BLOCK',
           (SELECT COUNT(*) FROM rpt_readmission_unit_quarter WHERE index_stays BETWEEN 1 AND 10 OR readmissions BETWEEN 1 AND 10)
         + (SELECT COUNT(*) FROM rpt_readmission_drg_facility WHERE index_stays BETWEEN 1 AND 10 OR readmissions BETWEEN 1 AND 10)
         + (SELECT COUNT(*) FROM rpt_los_drg_facility_month WHERE discharges BETWEEN 1 AND 10)
         + (SELECT COUNT(*) FROM rpt_satisfaction_unit_month WHERE responses BETWEEN 1 AND 10)
    UNION ALL
    SELECT 'DQ06', 'suppressed rows carry no rate', 'BLOCK',
           (SELECT COUNT(*) FROM rpt_readmission_unit_quarter WHERE is_suppressed AND readmission_rate IS NOT NULL)
         + (SELECT COUNT(*) FROM rpt_los_drg_facility_month WHERE is_suppressed AND (alos IS NOT NULL OR los_oe_ratio IS NOT NULL))
    UNION ALL
    SELECT 'DQ07', 'encounter_id unique in fact_encounter', 'BLOCK',
           (SELECT COUNT(*) - COUNT(DISTINCT encounter_id) FROM fact_encounter)
    UNION ALL
    SELECT 'DQ08', 'claim amounts: 0 <= paid <= allowed <= billed', 'BLOCK',
           (SELECT COUNT(*) FROM fact_claim WHERE paid_amount < 0 OR paid_amount > allowed_amount OR allowed_amount > billed_amount)
    UNION ALL
    SELECT 'DQ09', 'initially denied adjudicated claims have a denial reason', 'BLOCK',
           (SELECT COUNT(*) FROM fact_claim WHERE initial_denial_flag = 1 AND denial_reason_code IS NULL)
    UNION ALL
    SELECT 'DQ10', 'inpatient encounters reference valid DRG group and inpatient unit', 'BLOCK',
           (SELECT COUNT(*) FROM vw_ip_stays s
            LEFT JOIN dim_diagnosis_group g USING (drg_group_id)
            LEFT JOIN dim_department d USING (dept_id)
            WHERE g.drg_group_id IS NULL OR d.dept_id IS NULL OR NOT d.is_inpatient_unit)
    UNION ALL
    SELECT 'DQ11', 'ED timing: LWBS has no provider time, seen patients 0 <= door-to-provider <= ED LOS', 'BLOCK',
           (SELECT COUNT(*) FROM fact_ed_visit
            WHERE (is_lwbs AND door_to_provider_min IS NOT NULL)
               OR (NOT is_lwbs AND (door_to_provider_min IS NULL OR door_to_provider_min < 0
                                    OR door_to_provider_min > ed_los_min)))
    UNION ALL
    SELECT 'DQ12', 'admitted ED visits link to an inpatient encounter', 'WARN',
           (SELECT COUNT(*) FROM fact_ed_visit v LEFT JOIN vw_ip_stays s ON s.encounter_id = v.admitted_encounter_id
            WHERE v.is_admitted AND s.encounter_id IS NULL)
    UNION ALL
    SELECT 'DQ13', 'unit-days above 110% of staffed beds (surge)', 'WARN',
           (SELECT COUNT(*) FROM vw_census_daily WHERE occupancy_rate > 1.10)
    UNION ALL
    SELECT 'DQ14', 'raw encounters quarantined (discharge before admit / missing admit)', 'INFO',
           (SELECT COUNT(*) FROM quarantine_encounters)
    UNION ALL
    SELECT 'DQ15', 'raw claims quarantined (orphan or encounter quarantined)', 'INFO',
           (SELECT COUNT(*) FROM quarantine_claims)
)
SELECT check_id, check_name, severity, failed_rows,
       CASE WHEN severity = 'INFO' THEN 'INFO'
            WHEN failed_rows = 0 THEN 'PASS'
            WHEN severity = 'WARN' THEN 'WARN'
            ELSE 'FAIL' END AS status
FROM checks
ORDER BY check_id;
