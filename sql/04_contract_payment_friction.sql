-- =============================================================================
-- 04_contract_payment_friction.sql
-- Purpose : Quantify contract lock-in and payment-method friction, and size
--           the electronic-check population that intervention A can address.
-- Depends : stg_customer
-- =============================================================================

-- export: contract_payment_friction
WITH portfolio AS (
    SELECT 100.0 * SUM(churn_flag) / COUNT(*) AS portfolio_churn_pct FROM stg_customer
)
SELECT
    s.contract,
    s.payment_method,
    CASE WHEN s.payment_method LIKE '%(automatic)' THEN 'Auto-pay' ELSE 'Manual' END AS payment_channel,
    COUNT(*) AS customers,
    SUM(s.churn_flag) AS churned_customers,
    ROUND(100.0 * SUM(s.churn_flag) / COUNT(*), 4) AS churn_rate_pct,
    ROUND(100.0 * SUM(s.churn_flag) / COUNT(*) - (SELECT portfolio_churn_pct FROM portfolio), 4) AS churn_rate_vs_portfolio_pp,
    ROUND(AVG(s.monthly_charges), 4) AS arpu,
    ROUND(SUM(CASE WHEN s.churn_flag = 1 THEN s.monthly_charges ELSE 0 END), 2) AS churned_mrr_lost,
    ROUND(SUM(CASE WHEN s.churn_flag = 0 THEN s.monthly_charges ELSE 0 END), 2) AS active_mrr
FROM stg_customer s
GROUP BY s.contract, s.payment_method
ORDER BY churn_rate_pct DESC;

-- export: payment_channel_summary
SELECT
    CASE WHEN payment_method LIKE '%(automatic)' THEN 'Auto-pay' ELSE 'Manual' END AS payment_channel,
    COUNT(*) AS customers,
    SUM(churn_flag) AS churned_customers,
    ROUND(100.0 * SUM(churn_flag) / COUNT(*), 4) AS churn_rate_pct,
    ROUND(SUM(monthly_charges), 2) AS mrr,
    ROUND(SUM(CASE WHEN churn_flag = 1 THEN monthly_charges ELSE 0 END), 2) AS churned_mrr_lost,
    ROUND(AVG(monthly_charges), 4) AS arpu
FROM stg_customer
GROUP BY payment_channel
ORDER BY payment_channel;

-- export: autopay_migration_pool
-- Intervention A addressable pool: active electronic-check customers.
-- Baseline propensity is the observed snapshot churn rate of ALL electronic-check
-- customers (active and churned). Using it as a forward rate is a planning assumption.
SELECT
    'A' AS intervention_id,
    'Electronic check to auto-pay migration' AS intervention_name,
    COUNT(*) AS electronic_check_customers,
    SUM(CASE WHEN churn_flag = 0 THEN 1 ELSE 0 END) AS eligible_active_customers,
    SUM(churn_flag) AS churned_customers,
    ROUND(100.0 * SUM(churn_flag) / COUNT(*), 4) AS baseline_churn_rate_pct,
    ROUND(SUM(CASE WHEN churn_flag = 0 THEN monthly_charges ELSE 0 END), 2) AS eligible_active_mrr,
    ROUND(AVG(CASE WHEN churn_flag = 0 THEN monthly_charges END), 4) AS eligible_active_arpu,
    ROUND(SUM(CASE WHEN churn_flag = 1 THEN monthly_charges ELSE 0 END), 2) AS churned_mrr_lost,
    (SELECT ROUND(100.0 * SUM(churn_flag) / COUNT(*), 4)
       FROM stg_customer
      WHERE payment_method IN ('Bank transfer (automatic)', 'Credit card (automatic)')) AS autopay_churn_rate_pct
FROM stg_customer
WHERE payment_method = 'Electronic check';

-- export: contract_upgrade_pool
-- Intervention B: active month-to-month customers, tenure 1-12, MonthlyCharges
-- at or above the portfolio median MonthlyCharges (high-ARPU early tenure).
WITH median_charge AS (
    SELECT monthly_charges AS median_monthly_charges
    FROM (
        SELECT monthly_charges,
               ROW_NUMBER() OVER (ORDER BY monthly_charges) AS rn,
               COUNT(*) OVER () AS n
        FROM stg_customer
    )
    WHERE rn IN ((n + 1) / 2, (n + 2) / 2)
),
median_value AS (
    SELECT AVG(median_monthly_charges) AS median_monthly_charges FROM median_charge
),
segment AS (
    SELECT s.*
    FROM stg_customer s, median_value m
    WHERE s.contract = 'Month-to-month'
      AND s.tenure_months BETWEEN 1 AND 12
      AND s.monthly_charges >= m.median_monthly_charges
)
SELECT
    'B' AS intervention_id,
    'Month-to-month to one-year upgrade, high-ARPU early tenure' AS intervention_name,
    (SELECT ROUND(median_monthly_charges, 4) FROM median_value) AS high_arpu_threshold_monthly_charges,
    COUNT(*) AS segment_customers,
    SUM(CASE WHEN churn_flag = 0 THEN 1 ELSE 0 END) AS eligible_active_customers,
    SUM(churn_flag) AS churned_customers,
    ROUND(100.0 * SUM(churn_flag) / COUNT(*), 4) AS baseline_churn_rate_pct,
    ROUND(SUM(CASE WHEN churn_flag = 0 THEN monthly_charges ELSE 0 END), 2) AS eligible_active_mrr,
    ROUND(AVG(CASE WHEN churn_flag = 0 THEN monthly_charges END), 4) AS eligible_active_arpu,
    ROUND(SUM(CASE WHEN churn_flag = 1 THEN monthly_charges ELSE 0 END), 2) AS churned_mrr_lost
FROM segment;
