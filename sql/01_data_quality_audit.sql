-- =============================================================================
-- 01_data_quality_audit.sql
-- Purpose : Profile the raw IBM Telco Customer Churn extract and audit the
--           known TotalCharges defect (blank strings where tenure = 0).
-- Input   : raw_telco  (all columns loaded as TEXT, unmodified from the CSV)
-- Output  : stg_customer (typed, analysis-ready) plus DQ export tables.
-- Treatment decision (BA):
--   The 11 blank TotalCharges values all belong to tenure = 0 customers who
--   have not yet been invoiced. They are retained (not dropped) and
--   TotalCharges is set to 0.00, with total_charges_imputed_flag = 1 so the
--   imputation is auditable. MonthlyCharges is populated for these rows and
--   remains the MRR measure, so revenue KPIs are unaffected.
-- =============================================================================

DROP TABLE IF EXISTS stg_customer;
CREATE TABLE stg_customer AS
SELECT
    TRIM(customerID)                                   AS customer_id,
    TRIM(gender)                                       AS gender,
    CAST(SeniorCitizen AS INTEGER)                     AS senior_citizen,
    TRIM(Partner)                                      AS partner,
    TRIM(Dependents)                                   AS dependents,
    CAST(tenure AS INTEGER)                            AS tenure_months,
    TRIM(PhoneService)                                 AS phone_service,
    TRIM(MultipleLines)                                AS multiple_lines,
    TRIM(InternetService)                              AS internet_service,
    TRIM(OnlineSecurity)                               AS online_security,
    TRIM(OnlineBackup)                                 AS online_backup,
    TRIM(DeviceProtection)                             AS device_protection,
    TRIM(TechSupport)                                  AS tech_support,
    TRIM(StreamingTV)                                  AS streaming_tv,
    TRIM(StreamingMovies)                              AS streaming_movies,
    TRIM(Contract)                                     AS contract,
    TRIM(PaperlessBilling)                             AS paperless_billing,
    TRIM(PaymentMethod)                                AS payment_method,
    CAST(MonthlyCharges AS REAL)                       AS monthly_charges,
    NULLIF(TRIM(TotalCharges), '')                     AS total_charges_raw,
    CASE
        WHEN TRIM(TotalCharges) = '' THEN 0.0
        ELSE CAST(TotalCharges AS REAL)
    END                                                AS total_charges,
    CASE WHEN TRIM(TotalCharges) = '' THEN 1 ELSE 0 END AS total_charges_imputed_flag,
    TRIM(Churn)                                        AS churn,
    CASE WHEN TRIM(Churn) = 'Yes' THEN 1 ELSE 0 END     AS churn_flag
FROM raw_telco;

CREATE INDEX IF NOT EXISTS ix_stg_customer_id ON stg_customer (customer_id);

-- export: dq_totalcharges_blank_rows
-- Row-level evidence for every blank TotalCharges record.
SELECT
    customer_id,
    tenure_months,
    contract,
    payment_method,
    monthly_charges,
    total_charges_raw,
    total_charges AS total_charges_clean,
    total_charges_imputed_flag,
    churn
FROM stg_customer
WHERE total_charges_imputed_flag = 1
ORDER BY customer_id;

-- export: dq_rule_results
-- Rule catalogue. status = PASS when failed_records = 0, except informational
-- rules that document an expected, explained condition.
WITH rules AS (
    SELECT 'DQ-01' AS rule_id, 'Completeness' AS dimension,
           'Raw row count equals 7,043' AS rule_description,
           ABS((SELECT COUNT(*) FROM raw_telco) - 7043) AS failed_records,
           'Critical' AS severity
    UNION ALL
    SELECT 'DQ-02', 'Completeness', 'Raw column count equals 21',
           ABS((SELECT COUNT(*) FROM pragma_table_info('raw_telco')) - 21),
           'Critical'
    UNION ALL
    SELECT 'DQ-03', 'Uniqueness', 'customerID is unique',
           (SELECT COUNT(*) - COUNT(DISTINCT customer_id) FROM stg_customer),
           'Critical'
    UNION ALL
    SELECT 'DQ-04', 'Completeness', 'customerID is populated',
           (SELECT COUNT(*) FROM stg_customer WHERE customer_id IS NULL OR customer_id = ''),
           'Critical'
    UNION ALL
    SELECT 'DQ-05', 'Validity', 'tenure is an integer between 0 and 72',
           (SELECT COUNT(*) FROM stg_customer WHERE tenure_months IS NULL OR tenure_months < 0 OR tenure_months > 72),
           'High'
    UNION ALL
    SELECT 'DQ-06', 'Validity', 'MonthlyCharges is numeric and greater than 0',
           (SELECT COUNT(*) FROM stg_customer WHERE monthly_charges IS NULL OR monthly_charges <= 0),
           'High'
    UNION ALL
    SELECT 'DQ-07', 'Validity', 'TotalCharges is numeric whenever it is populated',
           (SELECT COUNT(*) FROM raw_telco
             WHERE TRIM(TotalCharges) <> ''
               AND TRIM(TotalCharges) GLOB '*[^0-9.]*'),
           'High'
    UNION ALL
    SELECT 'DQ-08', 'Completeness', 'TotalCharges is blank (known source defect)',
           (SELECT COUNT(*) FROM stg_customer WHERE total_charges_imputed_flag = 1),
           'Informational'
    UNION ALL
    SELECT 'DQ-09', 'Consistency', 'Every blank TotalCharges belongs to tenure = 0',
           (SELECT COUNT(*) FROM stg_customer WHERE total_charges_imputed_flag = 1 AND tenure_months <> 0),
           'High'
    UNION ALL
    SELECT 'DQ-10', 'Consistency', 'Every tenure = 0 customer has blank TotalCharges',
           (SELECT COUNT(*) FROM stg_customer WHERE tenure_months = 0 AND total_charges_imputed_flag = 0),
           'High'
    UNION ALL
    SELECT 'DQ-11', 'Consistency', 'Every tenure = 0 customer is still active (Churn = No)',
           (SELECT COUNT(*) FROM stg_customer WHERE tenure_months = 0 AND churn <> 'No'),
           'Medium'
    UNION ALL
    SELECT 'DQ-12', 'Validity', 'Churn is Yes or No',
           (SELECT COUNT(*) FROM stg_customer WHERE churn NOT IN ('Yes', 'No')),
           'Critical'
    UNION ALL
    SELECT 'DQ-13', 'Validity', 'SeniorCitizen is 0 or 1',
           (SELECT COUNT(*) FROM stg_customer WHERE senior_citizen NOT IN (0, 1)),
           'Medium'
    UNION ALL
    SELECT 'DQ-14', 'Validity', 'Contract is one of the three known terms',
           (SELECT COUNT(*) FROM stg_customer WHERE contract NOT IN ('Month-to-month', 'One year', 'Two year')),
           'High'
    UNION ALL
    SELECT 'DQ-15', 'Validity', 'PaymentMethod is one of the four known methods',
           (SELECT COUNT(*) FROM stg_customer
             WHERE payment_method NOT IN ('Electronic check', 'Mailed check', 'Bank transfer (automatic)', 'Credit card (automatic)')),
           'High'
    UNION ALL
    SELECT 'DQ-16', 'Validity', 'InternetService is DSL, Fiber optic or No',
           (SELECT COUNT(*) FROM stg_customer WHERE internet_service NOT IN ('DSL', 'Fiber optic', 'No')),
           'High'
    UNION ALL
    SELECT 'DQ-17', 'Consistency', 'Internet add-ons say "No internet service" exactly when InternetService = No',
           (SELECT COUNT(*) FROM stg_customer
             WHERE (internet_service = 'No' AND (online_security <> 'No internet service' OR tech_support <> 'No internet service'
                                                 OR online_backup <> 'No internet service' OR device_protection <> 'No internet service'
                                                 OR streaming_tv <> 'No internet service' OR streaming_movies <> 'No internet service'))
                OR (internet_service <> 'No' AND (online_security = 'No internet service' OR tech_support = 'No internet service'
                                                 OR online_backup = 'No internet service' OR device_protection = 'No internet service'
                                                 OR streaming_tv = 'No internet service' OR streaming_movies = 'No internet service'))),
           'Medium'
    UNION ALL
    SELECT 'DQ-18', 'Consistency', 'MultipleLines = "No phone service" exactly when PhoneService = No',
           (SELECT COUNT(*) FROM stg_customer
             WHERE (phone_service = 'No' AND multiple_lines <> 'No phone service')
                OR (phone_service <> 'No' AND multiple_lines = 'No phone service')),
           'Medium'
    UNION ALL
    SELECT 'DQ-19', 'Consistency', 'Reported TotalCharges is within 25% of tenure x MonthlyCharges (billing drift check)',
           (SELECT COUNT(*) FROM stg_customer
             WHERE tenure_months > 0
               AND ABS(total_charges - tenure_months * monthly_charges) > 0.25 * tenure_months * monthly_charges),
           'Informational'
)
SELECT
    rule_id,
    dimension,
    rule_description,
    failed_records,
    severity,
    CASE
        WHEN rule_id = 'DQ-08' THEN 'EXPLAINED'
        WHEN failed_records = 0 THEN 'PASS'
        WHEN severity = 'Informational' THEN 'REVIEW'
        ELSE 'FAIL'
    END AS status
FROM rules
ORDER BY rule_id;

-- export: dq_summary
SELECT
    (SELECT COUNT(*) FROM raw_telco)                                              AS raw_rows,
    (SELECT COUNT(*) FROM pragma_table_info('raw_telco'))                          AS raw_columns,
    (SELECT COUNT(DISTINCT customer_id) FROM stg_customer)                         AS distinct_customers,
    (SELECT COUNT(*) FROM stg_customer WHERE total_charges_imputed_flag = 1)        AS blank_total_charges,
    (SELECT COUNT(*) FROM stg_customer WHERE tenure_months = 0)                     AS tenure_zero_customers,
    (SELECT COUNT(*) FROM stg_customer WHERE total_charges_imputed_flag = 1
                                        AND tenure_months = 0)                     AS blank_total_charges_and_tenure_zero,
    (SELECT COUNT(*) FROM stg_customer WHERE total_charges_imputed_flag = 1
                                        AND churn = 'No')                          AS blank_total_charges_still_active,
    (SELECT ROUND(SUM(monthly_charges), 2) FROM stg_customer
      WHERE total_charges_imputed_flag = 1)                                        AS monthly_charges_of_imputed_rows,
    (SELECT ROUND(SUM(total_charges), 2) FROM stg_customer)                        AS total_charges_after_imputation,
    (SELECT COUNT(*) FROM stg_customer)                                            AS staged_rows;
