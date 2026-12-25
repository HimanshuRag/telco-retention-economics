-- =============================================================================
-- 03_tenure_cohort_survival.sql
-- Purpose : Tenure-band churn profile and a discrete-time survival / hazard
--           life table reconstructed from the snapshot.
-- Method  : Kaplan-Meier style life table.
--   at_risk(t)  = customers whose tenure >= t
--   events(t)   = churned customers whose tenure = t
--   censored(t) = active customers whose tenure = t
--   hazard(t)   = events(t) / at_risk(t)
--   survival(t) = product over k<=t of (1 - hazard(k))
-- Assumption: treating snapshot tenure as time-to-event assumes a roughly
--   stationary intake. It is a descriptive reconstruction, not a tracked cohort.
-- Tenure bands describe the snapshot mix. The churn share inside an early
-- tenure band is NOT the probability that a new customer churns in that window,
-- because customers who stayed longer have moved into later bands.
-- Depends : stg_customer
-- =============================================================================

-- export: tenure_band_summary
WITH banded AS (
    SELECT
        CASE
            WHEN tenure_months = 0 THEN '0 - New, not yet billed'
            WHEN tenure_months BETWEEN 1 AND 6 THEN '1-6 months'
            WHEN tenure_months BETWEEN 7 AND 12 THEN '7-12 months'
            WHEN tenure_months BETWEEN 13 AND 24 THEN '13-24 months'
            WHEN tenure_months BETWEEN 25 AND 48 THEN '25-48 months'
            ELSE '49-72 months'
        END AS tenure_band,
        CASE
            WHEN tenure_months = 0 THEN 0
            WHEN tenure_months BETWEEN 1 AND 6 THEN 1
            WHEN tenure_months BETWEEN 7 AND 12 THEN 2
            WHEN tenure_months BETWEEN 13 AND 24 THEN 3
            WHEN tenure_months BETWEEN 25 AND 48 THEN 4
            ELSE 5
        END AS band_order,
        monthly_charges,
        churn_flag
    FROM stg_customer
)
SELECT
    tenure_band,
    band_order,
    COUNT(*)                                                               AS customers,
    SUM(churn_flag)                                                        AS churned_customers,
    ROUND(100.0 * SUM(churn_flag) / COUNT(*), 4)                            AS snapshot_churn_share_pct,
    ROUND(SUM(monthly_charges), 2)                                         AS mrr,
    ROUND(SUM(CASE WHEN churn_flag = 1 THEN monthly_charges ELSE 0 END), 2) AS churned_mrr_lost,
    ROUND(AVG(monthly_charges), 4)                                         AS arpu
FROM banded
GROUP BY tenure_band, band_order
ORDER BY band_order;

-- export: tenure_survival_life_table
WITH RECURSIVE months(t) AS (
    SELECT 0
    UNION ALL
    SELECT t + 1 FROM months WHERE t < 72
),
life AS (
    SELECT
        m.t AS tenure_month,
        (SELECT COUNT(*) FROM stg_customer s WHERE s.tenure_months >= m.t) AS at_risk,
        (SELECT COUNT(*) FROM stg_customer s WHERE s.tenure_months = m.t AND s.churn_flag = 1) AS churn_events,
        (SELECT COUNT(*) FROM stg_customer s WHERE s.tenure_months = m.t AND s.churn_flag = 0) AS censored_active
    FROM months m
),
haz AS (
    SELECT
        tenure_month,
        at_risk,
        churn_events,
        censored_active,
        CASE WHEN at_risk = 0 THEN 0.0 ELSE 1.0 * churn_events / at_risk END AS hazard
    FROM life
)
SELECT
    tenure_month,
    at_risk,
    churn_events,
    censored_active,
    ROUND(hazard, 6) AS hazard_rate,
    ROUND(100.0 * hazard, 4) AS hazard_pct,
    ROUND(EXP(SUM(LN(1.0 - hazard)) OVER (ORDER BY tenure_month ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)), 6) AS survival_probability,
    ROUND(100.0 * EXP(SUM(LN(1.0 - hazard)) OVER (ORDER BY tenure_month ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)), 4) AS survival_pct
FROM haz
ORDER BY tenure_month;

-- export: tenure_survival_by_contract
WITH RECURSIVE months(t) AS (
    SELECT 0
    UNION ALL
    SELECT t + 1 FROM months WHERE t < 72
),
contracts AS (
    SELECT DISTINCT contract FROM stg_customer
),
life AS (
    SELECT
        c.contract,
        m.t AS tenure_month,
        (SELECT COUNT(*) FROM stg_customer s WHERE s.contract = c.contract AND s.tenure_months >= m.t) AS at_risk,
        (SELECT COUNT(*) FROM stg_customer s WHERE s.contract = c.contract AND s.tenure_months = m.t AND s.churn_flag = 1) AS churn_events
    FROM contracts c
    CROSS JOIN months m
),
haz AS (
    SELECT
        contract,
        tenure_month,
        at_risk,
        churn_events,
        CASE WHEN at_risk = 0 THEN 0.0 ELSE 1.0 * churn_events / at_risk END AS hazard
    FROM life
),
surv AS (
    SELECT
        contract,
        tenure_month,
        at_risk,
        churn_events,
        hazard,
        EXP(SUM(LN(1.0 - hazard)) OVER (PARTITION BY contract ORDER BY tenure_month ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)) AS survival_probability
    FROM haz
)
SELECT
    contract,
    tenure_month,
    at_risk,
    churn_events,
    ROUND(hazard, 6) AS hazard_rate,
    ROUND(survival_probability, 6) AS survival_probability,
    ROUND(100.0 * survival_probability, 4) AS survival_pct
FROM surv
ORDER BY contract, tenure_month;

-- export: tenure_band_by_contract
SELECT
    contract,
    CASE
        WHEN tenure_months = 0 THEN '0 - New, not yet billed'
        WHEN tenure_months BETWEEN 1 AND 6 THEN '1-6 months'
        WHEN tenure_months BETWEEN 7 AND 12 THEN '7-12 months'
        WHEN tenure_months BETWEEN 13 AND 24 THEN '13-24 months'
        WHEN tenure_months BETWEEN 25 AND 48 THEN '25-48 months'
        ELSE '49-72 months'
    END AS tenure_band,
    COUNT(*) AS customers,
    SUM(churn_flag) AS churned_customers,
    ROUND(100.0 * SUM(churn_flag) / COUNT(*), 4) AS snapshot_churn_share_pct,
    ROUND(SUM(CASE WHEN churn_flag = 1 THEN monthly_charges ELSE 0 END), 2) AS churned_mrr_lost
FROM stg_customer
GROUP BY contract, tenure_band
ORDER BY contract, MIN(tenure_months);
