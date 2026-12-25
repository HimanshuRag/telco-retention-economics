# Power BI Semantic Model and DAX Measure Pack

**Project:** Telco Retention Economics  
**Author:** Himanshu Raghav · [GitHub: HimanshuRag](https://github.com/HimanshuRag)

This pack maps the SQLite star-schema views in [`sql/06_powerbi_star_schema_views.sql`](../sql/06_powerbi_star_schema_views.sql) to a Power BI semantic model. The views are exported as CSV files under `outputs/tables/` so the model can be built without a SQLite connector.

## Source views and grain

| Power BI table | Source view / CSV | Grain | Role |
|---|---|---|---|
| Fact Subscription | `vw_fact_subscription` | One row per customer snapshot | Fact |
| Dim Customer | `vw_dim_customer` | One row per `customer_id` | Dimension |
| Dim Contract | `vw_dim_contract` | One row per contract term | Dimension |
| Dim Payment Method | `vw_dim_payment_method` | One row per payment method | Dimension |
| Dim Internet Service | `vw_dim_internet_service` | One row per internet service | Dimension |
| Dim Tenure Band | `vw_dim_tenure_band` | One row per tenure band | Dimension |

`vw_fact_subscription` contains 7,043 rows. Dimension counts: customer 7,043, contract 3, payment method 4, internet service 3, tenure band 6.

## Relationships

| From | To | Cardinality | Cross-filter |
|---|---|---|---|
| `vw_fact_subscription[customer_id]` | `vw_dim_customer[customer_id]` | Many-to-one | Single |
| `vw_fact_subscription[contract_key]` | `vw_dim_contract[contract_key]` | Many-to-one | Single |
| `vw_fact_subscription[payment_method_key]` | `vw_dim_payment_method[payment_method_key]` | Many-to-one | Single |
| `vw_fact_subscription[internet_service_key]` | `vw_dim_internet_service[internet_service_key]` | Many-to-one | Single |
| `vw_fact_subscription[tenure_band_key]` | `vw_dim_tenure_band[tenure_band_key]` | Many-to-one | Single |

Use single-direction filtering from dimensions to the fact. Do not relate dimensions to each other.

## Fact columns used by measures

| Column | Meaning |
|---|---|
| `mrr` | `MonthlyCharges`, the monthly recurring revenue proxy |
| `arr` | `MonthlyCharges * 12` |
| `active_mrr` | MRR when `churn_flag = 0`, otherwise 0 |
| `churned_mrr` | MRR when `churn_flag = 1`, otherwise 0. This is snapshot lost MRR, not a forecast |
| `churn_flag` | 1 if `Churn = Yes` |
| `total_charges` | Cleaned TotalCharges. The 11 blank source values, all tenure = 0, are stored as 0 |
| `total_charges_imputed_flag` | 1 for those 11 retained rows |
| `eligible_intervention_a` | Active electronic-check customer |
| `eligible_intervention_b` | Active month-to-month customer, tenure 1–12, MonthlyCharges at or above the portfolio median of 70.35 |
| `eligible_intervention_c` | Active fiber-optic customer, tenure 0–3, missing Tech Support or Online Security |

## Dimension attributes for slicers

- **Dim Contract:** `contract_name`, `contract_term_months`, `commitment_type`
- **Dim Payment Method:** `payment_method_name`, `payment_channel` (Auto-pay / Manual), `electronic_check_flag`
- **Dim Internet Service:** `internet_service_name`, `has_internet_flag`
- **Dim Tenure Band:** `tenure_band`, `tenure_min`, `tenure_max`, `tenure_band_key` for sort order
- **Dim Customer:** `gender`, `senior_citizen_label`, `partner`, `dependents`

## Measure pack

The full DAX is in [`dax_measures.dax`](dax_measures.dax). Recommended display folders:

| Folder | Measures |
|---|---|
| Volume | Customers, Active Customers, Churned Customers, Churn Rate |
| Revenue | Total MRR, Active MRR, Churned MRR Lost, Total ARR, Churned ARR Lost, MRR Lost Share, ARPU, ARPU Churned, ARPU Active, Share of Churned MRR |
| Data quality | TotalCharges Imputed Rows, Total Charges Billed |
| Friction | Electronic Check Customers, Electronic Check Churn Rate, Auto-pay Churn Rate, Manual Payment Churn Rate, Month-to-Month Churn Rate, Month-to-Month Share of Churned MRR |
| Interventions | Eligible Active A Auto-pay Migration, Eligible Active B Contract Upgrade, Eligible Active C Fiber Onboarding, Eligible Active Any Intervention, Eligible Active MRR A |
| Services | Fiber Churn Rate, No Tech Support Churn Rate, Tech Support Churn Rate, No Online Security Churn Rate, Online Security Churn Rate |

Format churn-rate measures as percentages with 2 decimals. Format MRR and ARR as currency with 2 decimals. The dataset does not name a currency; the portfolio presents charge units as $.

## Suggested report pages

1. **Executive retention scorecard.** Cards for Customers, Churn Rate, Total MRR, Churned MRR Lost, and Churned ARR Lost. A matrix of contract by payment method using Churned MRR Lost and Churn Rate.
2. **Tenure and survival.** Tenure-band churn share from the band dimension, with a note that early-band snapshot churn share is not a cohort survival probability. Survival itself is precomputed in `outputs/tables/tenure_survival_life_table.csv` and can be imported as a separate disconnected table.
3. **Service diagnostics.** Churn rate by tech support and online security, sliced by internet service.
4. **Intervention pool.** Eligible active counts for A, B and C, plus eligible active MRR. ROI scenarios live in `outputs/tables/intervention_business_case.csv` and should be imported as a separate assumption table, not calculated as if adoption and lift were source fields.

## Modeling notes

- The snapshot has no calendar date. Do not build a date table from this extract.
- `TotalCharges` is cumulative billed revenue, not MRR. Keep it out of MRR cards.
- Intervention ROI assumptions (adoption, relative churn reduction, incentive cost, 60% contribution margin) are BA modeling assumptions. They are documented in `outputs/tables/intervention_assumptions.csv` and are not columns in the IBM dataset.
