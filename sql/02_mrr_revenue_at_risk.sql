-- =============================================================================
-- 02_mrr_revenue_at_risk.sql
-- Purpose : Executive revenue KPIs and monthly recurring revenue (MRR) already
--           lost to churned customers, split by contract and payment method.
-- MRR     : MonthlyCharges on the customer snapshot.
-- MRR at risk (lost) : MonthlyCharges of customers with Churn = Yes.
-- ARR     : MRR x 12. Annualisation is a reporting convention.
-- Depends : stg_customer from 01_data_quality_audit.sql
-- =============================================================================

-- export: kpi_executive_summary
SELECT
    COUNT(*)                                                                 AS customers,
    SUM(CASE WHEN churn_flag = 0 THEN 1 ELSE 0 END)                           AS active_customers,
    SUM(churn_flag)                                                          AS churned_customers,
    ROUND(100.0 * SUM(churn_flag) / COUNT(*), 4)                              AS churn_rate_pct,
    ROUND(SUM(monthly_charges), 2)                                           AS total_mrr,
    ROUND(SUM(CASE WHEN churn_flag = 0 THEN monthly_charges ELSE 0 END), 2)   AS active_mrr,
    ROUND(SUM(CASE WHEN churn_flag = 1 THEN monthly_charges ELSE 0 END), 2)   AS churned_mrr_lost,
    ROUND(12 * SUM(monthly_charges), 2)                                      AS total_arr,
    ROUND(12 * SUM(CASE WHEN churn_flag = 1 THEN monthly_charges ELSE 0 END), 2) AS churned_arr_lost,
    ROUND(100.0 * SUM(CASE WHEN churn_flag = 1 THEN monthly_charges ELSE 0 END)
                / SUM(monthly_charges), 4)                                   AS pct_of_mrr_lost_to_churn,
    ROUND(AVG(monthly_charges), 4)                                           AS arpu_all,
    ROUND(AVG(CASE WHEN churn_flag = 1 THEN monthly_charges END), 4)          AS arpu_churned,
    ROUND(AVG(CASE WHEN churn_flag = 0 THEN monthly_charges END), 4)          AS arpu_active,
    ROUND(SUM(total_charges), 2)                                             AS total_charges_billed,
    SUM(total_charges_imputed_flag)                                          AS total_charges_imputed_rows
FROM stg_customer;

-- export: mrr_by_contract
SELECT
    contract,
    COUNT(*)                                                                 AS customers,
    SUM(churn_flag)                                                          AS churned_customers,
    ROUND(100.0 * SUM(churn_flag) / COUNT(*), 4)                              AS churn_rate_pct,
    ROUND(SUM(monthly_charges), 2)                                           AS mrr,
    ROUND(SUM(CASE WHEN churn_flag = 1 THEN monthly_charges ELSE 0 END), 2)   AS churned_mrr_lost,
    ROUND(SUM(CASE WHEN churn_flag = 0 THEN monthly_charges ELSE 0 END), 2)   AS active_mrr,
    ROUND(AVG(monthly_charges), 4)                                           AS arpu,
    ROUND(100.0 * SUM(CASE WHEN churn_flag = 1 THEN monthly_charges ELSE 0 END)
          / (SELECT SUM(monthly_charges) FROM stg_customer WHERE churn_flag = 1), 4) AS share_of_churned_mrr_pct
FROM stg_customer
GROUP BY contract
ORDER BY churned_mrr_lost DESC;

-- export: mrr_by_payment_method
SELECT
    payment_method,
    CASE WHEN payment_method LIKE '%(automatic)' THEN 'Auto-pay' ELSE 'Manual' END AS payment_channel,
    COUNT(*)                                                                 AS customers,
    SUM(churn_flag)                                                          AS churned_customers,
    ROUND(100.0 * SUM(churn_flag) / COUNT(*), 4)                              AS churn_rate_pct,
    ROUND(SUM(monthly_charges), 2)                                           AS mrr,
    ROUND(SUM(CASE WHEN churn_flag = 1 THEN monthly_charges ELSE 0 END), 2)   AS churned_mrr_lost,
    ROUND(AVG(monthly_charges), 4)                                           AS arpu,
    ROUND(100.0 * SUM(CASE WHEN churn_flag = 1 THEN monthly_charges ELSE 0 END)
          / (SELECT SUM(monthly_charges) FROM stg_customer WHERE churn_flag = 1), 4) AS share_of_churned_mrr_pct
FROM stg_customer
GROUP BY payment_method
ORDER BY churned_mrr_lost DESC;

-- export: mrr_at_risk_by_contract_payment
SELECT
    contract,
    payment_method,
    COUNT(*)                                                                 AS customers,
    SUM(CASE WHEN churn_flag = 0 THEN 1 ELSE 0 END)                           AS active_customers,
    SUM(churn_flag)                                                          AS churned_customers,
    ROUND(100.0 * SUM(churn_flag) / COUNT(*), 4)                              AS churn_rate_pct,
    ROUND(SUM(monthly_charges), 2)                                           AS mrr,
    ROUND(SUM(CASE WHEN churn_flag = 0 THEN monthly_charges ELSE 0 END), 2)   AS active_mrr,
    ROUND(SUM(CASE WHEN churn_flag = 1 THEN monthly_charges ELSE 0 END), 2)   AS churned_mrr_lost,
    ROUND(12 * SUM(CASE WHEN churn_flag = 1 THEN monthly_charges ELSE 0 END), 2) AS churned_arr_lost,
    ROUND(AVG(monthly_charges), 4)                                           AS arpu,
    ROUND(100.0 * SUM(CASE WHEN churn_flag = 1 THEN monthly_charges ELSE 0 END)
          / (SELECT SUM(monthly_charges) FROM stg_customer WHERE churn_flag = 1), 4) AS share_of_churned_mrr_pct
FROM stg_customer
GROUP BY contract, payment_method
ORDER BY churned_mrr_lost DESC;

-- export: mrr_by_internet_service
SELECT
    internet_service,
    COUNT(*)                                                                 AS customers,
    SUM(churn_flag)                                                          AS churned_customers,
    ROUND(100.0 * SUM(churn_flag) / COUNT(*), 4)                              AS churn_rate_pct,
    ROUND(SUM(monthly_charges), 2)                                           AS mrr,
    ROUND(SUM(CASE WHEN churn_flag = 1 THEN monthly_charges ELSE 0 END), 2)   AS churned_mrr_lost,
    ROUND(AVG(monthly_charges), 4)                                           AS arpu,
    ROUND(100.0 * SUM(CASE WHEN churn_flag = 1 THEN monthly_charges ELSE 0 END)
          / (SELECT SUM(monthly_charges) FROM stg_customer WHERE churn_flag = 1), 4) AS share_of_churned_mrr_pct
FROM stg_customer
GROUP BY internet_service
ORDER BY churned_mrr_lost DESC;
