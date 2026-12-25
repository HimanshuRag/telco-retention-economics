-- =============================================================================
-- 06_powerbi_star_schema_views.sql
-- Purpose : Star-schema views for the Power BI semantic model, plus the
--           customer-level intervention eligibility extract used by the
--           retention business case.
-- Grain   : vw_fact_subscription is one row per customer (snapshot).
-- Depends : stg_customer
-- =============================================================================

DROP VIEW IF EXISTS vw_dim_customer;
CREATE VIEW vw_dim_customer AS
SELECT
    customer_id,
    gender,
    senior_citizen,
    CASE WHEN senior_citizen = 1 THEN 'Senior' ELSE 'Non-senior' END AS senior_citizen_label,
    partner,
    dependents
FROM stg_customer;

DROP VIEW IF EXISTS vw_dim_contract;
CREATE VIEW vw_dim_contract AS
SELECT
    ROW_NUMBER() OVER (ORDER BY CASE contract WHEN 'Month-to-month' THEN 1 WHEN 'One year' THEN 2 ELSE 3 END) AS contract_key,
    contract AS contract_name,
    CASE contract WHEN 'Month-to-month' THEN 1 WHEN 'One year' THEN 12 ELSE 24 END AS contract_term_months,
    CASE WHEN contract = 'Month-to-month' THEN 'No commitment' ELSE 'Term commitment' END AS commitment_type
FROM (SELECT DISTINCT contract FROM stg_customer);

DROP VIEW IF EXISTS vw_dim_payment_method;
CREATE VIEW vw_dim_payment_method AS
SELECT
    ROW_NUMBER() OVER (ORDER BY payment_method) AS payment_method_key,
    payment_method AS payment_method_name,
    CASE WHEN payment_method LIKE '%(automatic)' THEN 'Auto-pay' ELSE 'Manual' END AS payment_channel,
    CASE WHEN payment_method = 'Electronic check' THEN 1 ELSE 0 END AS electronic_check_flag
FROM (SELECT DISTINCT payment_method FROM stg_customer);

DROP VIEW IF EXISTS vw_dim_internet_service;
CREATE VIEW vw_dim_internet_service AS
SELECT
    ROW_NUMBER() OVER (ORDER BY internet_service) AS internet_service_key,
    internet_service AS internet_service_name,
    CASE WHEN internet_service = 'No' THEN 0 ELSE 1 END AS has_internet_flag
FROM (SELECT DISTINCT internet_service FROM stg_customer);

DROP VIEW IF EXISTS vw_dim_tenure_band;
CREATE VIEW vw_dim_tenure_band AS
SELECT 0 AS tenure_band_key, '0 - New, not yet billed' AS tenure_band, 0 AS tenure_min, 0 AS tenure_max
UNION ALL SELECT 1, '1-6 months', 1, 6
UNION ALL SELECT 2, '7-12 months', 7, 12
UNION ALL SELECT 3, '13-24 months', 13, 24
UNION ALL SELECT 4, '25-48 months', 25, 48
UNION ALL SELECT 5, '49-72 months', 49, 72;

DROP VIEW IF EXISTS vw_fact_subscription;
CREATE VIEW vw_fact_subscription AS
WITH median_value AS (
    SELECT AVG(monthly_charges) AS median_monthly_charges
    FROM (
        SELECT monthly_charges,
               ROW_NUMBER() OVER (ORDER BY monthly_charges) AS rn,
               COUNT(*) OVER () AS n
        FROM stg_customer
    )
    WHERE rn IN ((n + 1) / 2, (n + 2) / 2)
)
SELECT
    s.customer_id,
    c.contract_key,
    p.payment_method_key,
    i.internet_service_key,
    CASE
        WHEN s.tenure_months = 0 THEN 0
        WHEN s.tenure_months BETWEEN 1 AND 6 THEN 1
        WHEN s.tenure_months BETWEEN 7 AND 12 THEN 2
        WHEN s.tenure_months BETWEEN 13 AND 24 THEN 3
        WHEN s.tenure_months BETWEEN 25 AND 48 THEN 4
        ELSE 5
    END AS tenure_band_key,
    s.tenure_months,
    s.monthly_charges,
    s.monthly_charges AS mrr,
    s.monthly_charges * 12 AS arr,
    s.total_charges,
    s.total_charges_imputed_flag,
    s.churn_flag,
    CASE WHEN s.churn_flag = 1 THEN s.monthly_charges ELSE 0 END AS churned_mrr,
    CASE WHEN s.churn_flag = 0 THEN s.monthly_charges ELSE 0 END AS active_mrr,
    s.paperless_billing,
    s.online_security,
    s.tech_support,
    s.online_backup,
    s.device_protection,
    s.streaming_tv,
    s.streaming_movies,
    (CASE WHEN s.online_security = 'Yes' THEN 1 ELSE 0 END
   + CASE WHEN s.online_backup = 'Yes' THEN 1 ELSE 0 END
   + CASE WHEN s.device_protection = 'Yes' THEN 1 ELSE 0 END
   + CASE WHEN s.tech_support = 'Yes' THEN 1 ELSE 0 END
   + CASE WHEN s.streaming_tv = 'Yes' THEN 1 ELSE 0 END
   + CASE WHEN s.streaming_movies = 'Yes' THEN 1 ELSE 0 END) AS addon_count,
    CASE WHEN s.churn_flag = 0 AND s.payment_method = 'Electronic check' THEN 1 ELSE 0 END AS eligible_intervention_a,
    CASE WHEN s.churn_flag = 0
          AND s.contract = 'Month-to-month'
          AND s.tenure_months BETWEEN 1 AND 12
          AND s.monthly_charges >= (SELECT median_monthly_charges FROM median_value)
         THEN 1 ELSE 0 END AS eligible_intervention_b,
    CASE WHEN s.churn_flag = 0
          AND s.internet_service = 'Fiber optic'
          AND s.tenure_months BETWEEN 0 AND 3
          AND (s.tech_support = 'No' OR s.online_security = 'No')
         THEN 1 ELSE 0 END AS eligible_intervention_c
FROM stg_customer s
JOIN vw_dim_contract c ON c.contract_name = s.contract
JOIN vw_dim_payment_method p ON p.payment_method_name = s.payment_method
JOIN vw_dim_internet_service i ON i.internet_service_name = s.internet_service;

-- export: vw_dim_customer
SELECT * FROM vw_dim_customer ORDER BY customer_id;

-- export: vw_dim_contract
SELECT * FROM vw_dim_contract ORDER BY contract_key;

-- export: vw_dim_payment_method
SELECT * FROM vw_dim_payment_method ORDER BY payment_method_key;

-- export: vw_dim_internet_service
SELECT * FROM vw_dim_internet_service ORDER BY internet_service_key;

-- export: vw_dim_tenure_band
SELECT * FROM vw_dim_tenure_band ORDER BY tenure_band_key;

-- export: vw_fact_subscription
SELECT * FROM vw_fact_subscription ORDER BY customer_id;

-- export: intervention_customer_eligibility
-- Customer grain for the business case, including segment baseline churn rates
-- computed on the full segment (active + churned), not only active customers.
WITH median_value AS (
    SELECT AVG(monthly_charges) AS median_monthly_charges
    FROM (
        SELECT monthly_charges,
               ROW_NUMBER() OVER (ORDER BY monthly_charges) AS rn,
               COUNT(*) OVER () AS n
        FROM stg_customer
    )
    WHERE rn IN ((n + 1) / 2, (n + 2) / 2)
),
flags AS (
    SELECT
        s.*,
        CASE WHEN s.payment_method = 'Electronic check' THEN 1 ELSE 0 END AS in_segment_a,
        CASE WHEN s.contract = 'Month-to-month'
              AND s.tenure_months BETWEEN 1 AND 12
              AND s.monthly_charges >= (SELECT median_monthly_charges FROM median_value)
             THEN 1 ELSE 0 END AS in_segment_b,
        CASE WHEN s.internet_service = 'Fiber optic'
              AND s.tenure_months BETWEEN 0 AND 3
              AND (s.tech_support = 'No' OR s.online_security = 'No')
             THEN 1 ELSE 0 END AS in_segment_c
    FROM stg_customer s
)
SELECT
    customer_id,
    contract,
    payment_method,
    internet_service,
    tenure_months,
    monthly_charges,
    churn_flag,
    tech_support,
    online_security,
    in_segment_a,
    in_segment_b,
    in_segment_c,
    CASE WHEN churn_flag = 0 AND in_segment_a = 1 THEN 1 ELSE 0 END AS eligible_active_a,
    CASE WHEN churn_flag = 0 AND in_segment_b = 1 THEN 1 ELSE 0 END AS eligible_active_b,
    CASE WHEN churn_flag = 0 AND in_segment_c = 1 THEN 1 ELSE 0 END AS eligible_active_c
FROM flags
WHERE in_segment_a = 1 OR in_segment_b = 1 OR in_segment_c = 1
ORDER BY customer_id;

-- export: star_schema_row_counts
SELECT 'vw_dim_customer' AS view_name, COUNT(*) AS row_count FROM vw_dim_customer
UNION ALL SELECT 'vw_dim_contract', COUNT(*) FROM vw_dim_contract
UNION ALL SELECT 'vw_dim_payment_method', COUNT(*) FROM vw_dim_payment_method
UNION ALL SELECT 'vw_dim_internet_service', COUNT(*) FROM vw_dim_internet_service
UNION ALL SELECT 'vw_dim_tenure_band', COUNT(*) FROM vw_dim_tenure_band
UNION ALL SELECT 'vw_fact_subscription', COUNT(*) FROM vw_fact_subscription;
