-- =============================================================================
-- 05_service_bundle_diagnostics.sql
-- Purpose : Service-mix churn drivers and the fiber early-life support gap
--           that intervention C addresses.
-- Depends : stg_customer
-- =============================================================================

-- export: service_bundle_churn_drivers
WITH services AS (
    SELECT 'Online security' AS service, online_security AS status, churn_flag, monthly_charges, internet_service FROM stg_customer
    UNION ALL
    SELECT 'Tech support', tech_support, churn_flag, monthly_charges, internet_service FROM stg_customer
    UNION ALL
    SELECT 'Online backup', online_backup, churn_flag, monthly_charges, internet_service FROM stg_customer
    UNION ALL
    SELECT 'Device protection', device_protection, churn_flag, monthly_charges, internet_service FROM stg_customer
    UNION ALL
    SELECT 'Streaming TV', streaming_tv, churn_flag, monthly_charges, internet_service FROM stg_customer
    UNION ALL
    SELECT 'Streaming movies', streaming_movies, churn_flag, monthly_charges, internet_service FROM stg_customer
)
SELECT
    service,
    status,
    COUNT(*) AS customers,
    SUM(churn_flag) AS churned_customers,
    ROUND(100.0 * SUM(churn_flag) / COUNT(*), 4) AS churn_rate_pct,
    ROUND(AVG(monthly_charges), 4) AS arpu,
    ROUND(SUM(CASE WHEN churn_flag = 1 THEN monthly_charges ELSE 0 END), 2) AS churned_mrr_lost
FROM services
WHERE internet_service <> 'No'
GROUP BY service, status
ORDER BY service, status;

-- export: internet_addon_gap
-- Fiber vs DSL, customers lacking tech support or online security.
SELECT
    internet_service,
    CASE
        WHEN tech_support = 'Yes' AND online_security = 'Yes' THEN 'Both support and security'
        WHEN tech_support = 'Yes' OR online_security = 'Yes' THEN 'One of support or security'
        ELSE 'Neither support nor security'
    END AS protection_bundle,
    COUNT(*) AS customers,
    SUM(churn_flag) AS churned_customers,
    ROUND(100.0 * SUM(churn_flag) / COUNT(*), 4) AS churn_rate_pct,
    ROUND(AVG(monthly_charges), 4) AS arpu,
    ROUND(SUM(CASE WHEN churn_flag = 1 THEN monthly_charges ELSE 0 END), 2) AS churned_mrr_lost
FROM stg_customer
WHERE internet_service IN ('DSL', 'Fiber optic')
GROUP BY internet_service, protection_bundle
ORDER BY internet_service, churn_rate_pct DESC;

-- export: addon_count_churn
SELECT
    internet_service,
    (CASE WHEN online_security = 'Yes' THEN 1 ELSE 0 END
   + CASE WHEN online_backup = 'Yes' THEN 1 ELSE 0 END
   + CASE WHEN device_protection = 'Yes' THEN 1 ELSE 0 END
   + CASE WHEN tech_support = 'Yes' THEN 1 ELSE 0 END
   + CASE WHEN streaming_tv = 'Yes' THEN 1 ELSE 0 END
   + CASE WHEN streaming_movies = 'Yes' THEN 1 ELSE 0 END) AS addon_count,
    COUNT(*) AS customers,
    SUM(churn_flag) AS churned_customers,
    ROUND(100.0 * SUM(churn_flag) / COUNT(*), 4) AS churn_rate_pct,
    ROUND(AVG(monthly_charges), 4) AS arpu
FROM stg_customer
WHERE internet_service IN ('DSL', 'Fiber optic')
GROUP BY internet_service, addon_count
ORDER BY internet_service, addon_count;

-- export: fiber_onboarding_pool
-- Intervention C: active fiber-optic customers in tenure months 0-3
-- (first ~90 days) who lack Tech Support or Online Security (status = 'No').
WITH segment AS (
    SELECT *
    FROM stg_customer
    WHERE internet_service = 'Fiber optic'
      AND tenure_months BETWEEN 0 AND 3
      AND (tech_support = 'No' OR online_security = 'No')
)
SELECT
    'C' AS intervention_id,
    'Fiber-optic first-90-day onboarding and support bundle' AS intervention_name,
    COUNT(*) AS segment_customers,
    SUM(CASE WHEN churn_flag = 0 THEN 1 ELSE 0 END) AS eligible_active_customers,
    SUM(churn_flag) AS churned_customers,
    ROUND(100.0 * SUM(churn_flag) / COUNT(*), 4) AS baseline_churn_rate_pct,
    ROUND(SUM(CASE WHEN churn_flag = 0 THEN monthly_charges ELSE 0 END), 2) AS eligible_active_mrr,
    ROUND(AVG(CASE WHEN churn_flag = 0 THEN monthly_charges END), 4) AS eligible_active_arpu,
    ROUND(SUM(CASE WHEN churn_flag = 1 THEN monthly_charges ELSE 0 END), 2) AS churned_mrr_lost
FROM segment;

-- export: fiber_early_tenure_context
SELECT
    CASE WHEN tenure_months <= 3 THEN 'Tenure 0-3 months' ELSE 'Tenure 4+ months' END AS tenure_window,
    internet_service,
    COUNT(*) AS customers,
    SUM(churn_flag) AS churned_customers,
    ROUND(100.0 * SUM(churn_flag) / COUNT(*), 4) AS snapshot_churn_share_pct,
    ROUND(SUM(CASE WHEN churn_flag = 1 THEN monthly_charges ELSE 0 END), 2) AS churned_mrr_lost
FROM stg_customer
WHERE internet_service IN ('DSL', 'Fiber optic')
GROUP BY tenure_window, internet_service
ORDER BY internet_service, tenure_window;
