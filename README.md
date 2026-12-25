# Telco Retention Economics — MRR at Risk, Survival and Intervention ROI

**Senior Business Analyst portfolio project by Himanshu Raghav** · [GitHub: HimanshuRag](https://github.com/HimanshuRag)

An end-to-end **SQL analytics, revenue-at-risk, tenure survival and retention business-case** study. A reproducible Python ETL loads the customer extract into SQLite, a modular SQL suite audits data quality and builds a Power BI star schema, and a scenario model sizes three retention interventions in contribution-margin terms.

> **Data disclosure.** This project uses the **real public IBM Telco Customer Churn dataset** (`WA_Fn-UseC_-Telco-Customer-Churn.csv`): **7,043 customer rows and 21 columns**. It is not synthetic. Financial and cost inputs in the intervention ROI model — adoption rates, relative churn reduction, incentive costs, the 10% contract discount, the 60% contribution margin, and the 12-month planning horizon — are **explicit BA modeling assumptions**. They are not fields in the raw dataset.

**Skills demonstrated:** SQL (CTEs, window functions, recursive life tables, star-schema views) · Python ETL · Data-quality audit · MRR / ARR revenue-at-risk analysis · Tenure survival reconstruction · Intervention business case and sensitivity · Power BI semantic model and DAX · Power Automate workflow design

---

## Executive summary

The snapshot contains **7,043 customers**. **1,869 have churned (26.5370%)**. Snapshot MRR is **456,116.60**, of which **139,130.85** sits with customers who have already churned (**30.5034%** of MRR). Annualized, that lost MRR is **1,669,570.20** of ARR.

Churn is concentrated in flexible contracts and electronic-check payment:

- Month-to-month customers are **3,875** accounts with a **42.7097%** churn rate, and they account for **120,847.10** of lost MRR, **86.8586%** of all churned MRR.
- Electronic check is used by **2,365** customers, with a **45.2854%** churn rate and **84,288.75** of lost MRR (**60.5824%** of churned MRR).
- The single worst cell is **month-to-month + electronic check**: **1,850** customers, **53.7297%** churn, **77,315.60** lost MRR, **55.5704%** of all churned MRR.
- Auto-pay churn is **15.9817%** (3,066 customers), versus **34.6744%** for manual payment (3,977 customers).
- Fiber optic accounts for **114,300.05** of lost MRR (**82.1529%**), with a **41.8928%** churn rate.

A de-duplicated three-intervention retention program, evaluated on **1,384** active customers who qualify for at least one offer, has a base-scenario net benefit of **16,330.17**, ROI of **123.56%**, and payback of **5.37 months**. The conservative portfolio case is still positive (ROI **30.92%**). The one-year upgrade is the weak case: standalone conservative ROI is **-16.32%**, and a 50% haircut to the baseline churn propensity turns its base ROI negative.

---

## Key findings

| # | Finding | Evidence |
|---|---|---|
| 1 | 7,043 customers, 5,174 active, 1,869 churned, churn rate 26.5370%. Total MRR 456,116.60; active MRR 316,985.75; churned MRR lost 139,130.85. | `kpi_executive_summary.csv` |
| 2 | Month-to-month churn rate is 42.7097%, versus 11.2695% on one-year and 2.8319% on two-year contracts. Month-to-month holds 86.8586% of churned MRR. | `mrr_by_contract.csv` |
| 3 | Month-to-month electronic check is the largest lost-MRR cell: 77,315.60, 55.5704% of churned MRR, churn rate 53.7297%. | `mrr_at_risk_by_contract_payment.csv` |
| 4 | Electronic-check churn is 45.2854%. Auto-pay churn is 15.9817%. | `mrr_by_payment_method.csv`, `payment_channel_summary.csv` |
| 5 | Life-table hazard is highest in month 1: 5.4039%. Estimated survival is 94.5961% at month 1, 84.3200% at month 12, and 59.2790% at month 72. | `tenure_survival_life_table.csv` |
| 6 | Month-to-month estimated survival is 70.3097% at month 12. One-year survival is 99.0808% and two-year survival is 100.0000% at month 12. | `tenure_survival_by_contract.csv` |
| 7 | Among internet customers, churn is 41.7667% without online security versus 14.6112% with it, and 41.6355% without tech support versus 15.1663% with it. Streaming gaps are much smaller. | `service_bundle_churn_drivers.csv` |
| 8 | Fiber customers with neither tech support nor online security: 1,765 customers, 55.0142% churn, 82,817.75 lost MRR. Fiber customers with both: 374 customers, 14.1711% churn. | `internet_addon_gap.csv` |

Tenure-band snapshot churn share is 53.3333% for tenure 1–6 months (1,470 customers) and 9.5132% for tenure 49–72 months. That band share is **not** the probability that a new customer churns in the first six months, because customers who stayed longer are counted in later bands. The life table is the survival view, and it assumes roughly stationary intake.

---

## Data source and verification

| Item | Value |
|---|---|
| Dataset | Real public IBM Telco Customer Churn dataset |
| Canonical file | `WA_Fn-UseC_-Telco-Customer-Churn.csv` |
| Committed source URL | https://raw.githubusercontent.com/treselle-systems/customer_churn_analysis/master/WA_Fn-UseC_-Telco-Customer-Churn.csv |
| Mirror checked | https://raw.githubusercontent.com/plotly/datasets/master/telco-customer-churn-by-IBM.csv |
| Verified shape | 7,043 data rows, 21 columns, 7,043 distinct `customerID` values |
| Mirror comparison | The plotly mirror is the same content with CRLF line endings. After stripping CR, the two files are identical. The committed file uses LF. |

`scripts/download_data.py` downloads the file if it is missing, and otherwise verifies the local copy.

---

## Data-quality findings

The raw file is loaded as TEXT so blank `TotalCharges` values are preserved.

| Check | Result |
|---|---|
| Rows / columns | 7,043 / 21 |
| Distinct customers | 7,043 |
| Blank `TotalCharges` | **11** |
| Customers with tenure = 0 | **11** |
| Blank `TotalCharges` and tenure = 0 | **11** |
| Those 11 customers still active (`Churn = No`) | **11** |
| Monthly charges on the 11 rows | 455.60 |
| `TotalCharges` after treatment | 16,056,168.70 |

**Treatment.** The 11 blank `TotalCharges` values are the known source defect: new customers with tenure = 0 who have not yet been billed a total. They are **retained**, not dropped. `TotalCharges` is set to **0.00** and `total_charges_imputed_flag = 1`. MRR uses `MonthlyCharges`, which is populated on these rows, so revenue KPIs do not depend on the imputation.

The SQL audit is in [`sql/01_data_quality_audit.sql`](sql/01_data_quality_audit.sql). Rule DQ-08 records the 11 blanks as EXPLAINED. DQ-09 and DQ-10 confirm the blanks and tenure = 0 are the same 11 rows. DQ-19 flags 27 populated rows where reported `TotalCharges` differs from `tenure × MonthlyCharges` by more than 25%. That is an informational billing-drift review, not a reason to drop rows.

---

## Architecture

```mermaid
flowchart LR
    D[scripts/download_data.py] --> R[data/raw/WA_Fn-UseC_-Telco-Customer-Churn.csv]
    R --> E[scripts/run_analysis.py]
    E --> DB[(SQLite data/processed/telco_retention.db)]
    DB --> Q1[sql/01 data quality]
    Q1 --> Q2[sql/02 MRR at risk]
    Q2 --> Q3[sql/03 tenure survival]
    Q3 --> Q4[sql/04 contract and payment friction]
    Q4 --> Q5[sql/05 service bundles]
    Q5 --> Q6[sql/06 Power BI star schema]
    Q6 --> T[outputs/tables]
    T --> B[3-intervention ROI business case]
    B --> C[outputs/charts PNG and SVG]
    Q6 --> P[powerbi semantic model and DAX]
    B --> A[automation Power Automate spec]
```

| Path | Role |
|---|---|
| `sql/01_data_quality_audit.sql` | Raw profile, TotalCharges blank audit, typed `stg_customer` |
| `sql/02_mrr_revenue_at_risk.sql` | Executive KPIs and MRR lost by contract, payment and internet service |
| `sql/03_tenure_cohort_survival.sql` | Tenure bands and Kaplan-Meier style life table |
| `sql/04_contract_payment_friction.sql` | Contract × payment friction and intervention A/B pools |
| `sql/05_service_bundle_diagnostics.sql` | Add-on churn drivers and fiber onboarding pool |
| `sql/06_powerbi_star_schema_views.sql` | Star-schema views and customer-level intervention eligibility |
| `scripts/run_analysis.py` | Load, execute SQL, export tables, business case, charts |
| `scripts/verify_outputs.py` | One verification pass over pipeline outputs and README figures |
| `powerbi/` | Semantic model notes and DAX measure pack |
| `automation/` | Retention alert workflow specification |

---

## Charts

![MRR by contract and payment method](outputs/charts/01_mrr_at_risk_by_contract_payment.svg)

![Tenure churn hazard and survival](outputs/charts/02_tenure_churn_hazard_and_survival.svg)

![Service bundle churn drivers](outputs/charts/03_service_bundle_churn_drivers.svg)

![Intervention ROI and sensitivity](outputs/charts/04_intervention_roi_and_sensitivity.svg)

SVG versions of the same charts are in `outputs/charts/`.

---

## Retention business case

### Segment volumes from the dataset

Eligible customers are **active** customers in the segment. The baseline churn rate is the observed snapshot churn rate of the **whole segment**, including customers who already churned.

| Intervention | Segment definition | Segment customers | Eligible active | Baseline churn rate | Eligible active MRR | Eligible active ARPU |
|---|---|---:|---:|---:|---:|---:|
| A. Electronic-check to auto-pay migration | Payment method = Electronic check | 2,365 | 1,294 | 45.2854% | 96,056.25 | 74.2320 |
| B. Month-to-month to one-year upgrade | Month-to-month, tenure 1–12, MonthlyCharges >= portfolio median 70.35 | 816 | 247 | 69.7304% | 20,261.50 | 82.0304 |
| C. Fiber first-90-day onboarding and support bundle | Fiber optic, tenure 0–3, Tech Support = No or Online Security = No | 429 | 98 | 77.1562% | 7,737.15 | 78.9505 |

**Planning assumption.** The snapshot churn rate is used as a forward planning propensity for the active eligible base over a 12-month horizon. The extract does not document an observation window, and early-tenure snapshot churn shares can overstate the future churn of customers who are still active. This is a BA modeling assumption.

### Cost and scenario assumptions

These inputs are **not in the IBM dataset**.

| Intervention | Unit cost assumption | Conservative adoption / relative churn reduction | Base | Upside |
|---|---|---|---|---|
| A | One-time bill credit of 15 per adopter | 25% / 10% | 40% / 18% | 55% / 25% |
| B | 10% discount on monthly charges for 12 months, charged on every adopter | 15% / 20% | 25% / 30% | 35% / 40% |
| C | Onboarding and bundle subsidy of 40 per enrolled customer | 40% / 12% | 60% / 20% | 75% / 30% |

Contribution margin assumption: **60%** of annual revenue saved. Incentive cost is deducted in full, including the contract discount, which is conservative if some costs are variable.

Formulas:

- Adopters = eligible active × adoption rate
- Avoided churners = adopters × baseline churn rate × relative churn reduction
- Annual ARR saved = avoided churners × eligible active ARPU × 12
- Program cost = adopters × unit incentive cost
- Net benefit = annual ARR saved × 60% − program cost
- ROI % = net benefit / program cost × 100
- Payback months = program cost / (annual contribution saved / 12)

### Standalone ROI

| Intervention | Scenario | Adopters | Avoided churners | Annual ARR saved | Program cost | Net benefit | ROI % | Payback months |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| A | Conservative | 323.5000 | 14.6498 | 13,049.84 | 4,852.50 | 2,977.40 | 61.36 | 7.44 |
| A | Base | 517.6000 | 42.1915 | 37,583.54 | 7,764.00 | 14,786.12 | 190.44 | 4.13 |
| A | Upside | 711.7000 | 80.5741 | 71,774.12 | 10,675.50 | 32,388.97 | 303.40 | 2.97 |
| B | Conservative | 37.0500 | 5.1670 | 5,086.23 | 3,647.07 | -595.33 | -16.32 | 14.34 |
| B | Base | 61.7500 | 12.9176 | 12,715.58 | 6,078.45 | 1,550.90 | 25.51 | 9.56 |
| B | Upside | 86.4500 | 24.1128 | 23,735.75 | 8,509.83 | 5,731.62 | 67.35 | 7.17 |
| C | Conservative | 39.2000 | 3.6294 | 3,438.54 | 1,568.00 | 495.12 | 31.58 | 9.12 |
| C | Base | 58.8000 | 9.0736 | 8,596.35 | 2,352.00 | 2,805.81 | 119.29 | 5.47 |
| C | Upside | 73.5000 | 17.0129 | 16,118.16 | 2,940.00 | 6,730.90 | 228.94 | 3.65 |

Standalone cases overlap. Active overlap: A and B = 161, A and C = 66, B and C = 79, all three = 51. The union is 1,384.

### De-duplicated portfolio

Priority: **C, then B, then A**. Assigned active customers: C 98, B 168, A 1,118.

| Scenario | Assigned active | Avoided churners | Annual ARR saved | Program cost | Net benefit | ROI % | Payback months |
|---|---:|---:|---:|---:|---:|---:|---:|
| Conservative | 1,384 | 19.8011 | 18,011.12 | 8,254.18 | 2,552.49 | 30.92 | 9.17 |
| Base | 1,384 | 54.3125 | 49,243.85 | 13,216.14 | 16,330.17 | 123.56 | 5.37 |
| Upside | 1,384 | 103.0285 | 93,369.26 | 17,982.10 | 38,039.46 | 211.54 | 3.85 |

### Sensitivity

Holding base adoption fixed and cutting the baseline churn propensity by 50%:

| Intervention | ROI % | Net benefit | Payback months |
|---|---:|---:|---:|
| A | 45.22 | 3,511.06 | 8.26 |
| B | -37.24 | -2,263.78 | 19.12 |
| C | 9.65 | 226.91 | 10.94 |

**Recommendation.** Prioritize A, the electronic-check to auto-pay migration, because it has the largest eligible active pool and remains positive under the propensity haircut. Run C as a small, time-critical onboarding program. Treat B as a test, not a scaled offer: its discount is expensive relative to avoided churn, and it does not survive the conservative case or the 50% propensity haircut.

Observed differences between electronic check and auto-pay, or between month-to-month and one-year contracts, are associations. They inform the direction of the offers. They are not measured causal effects.

---

## Power BI and Power Automate

- Semantic model, relationships and measure folders: [`powerbi/semantic_model_and_dax.md`](powerbi/semantic_model_and_dax.md)
- DAX measures: [`powerbi/dax_measures.dax`](powerbi/dax_measures.dax)
- Retention alert workflow, SLA tiers and monitoring KPIs: [`automation/power_automate_retention_workflow.md`](automation/power_automate_retention_workflow.md)

---

## How to reproduce

```bash
cd telco-retention-economics
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python scripts/download_data.py
python scripts/run_analysis.py
python scripts/verify_outputs.py
```

`run_analysis.py` rebuilds `data/processed/telco_retention.db`, executes the six SQL files in order, writes `outputs/tables/*.csv`, and writes the four charts as PNG and SVG.

`verify_outputs.py` reruns the pipeline, checks that every SQL export is non-empty, checks README figures against the exported tables and SQLite, and checks that all eight chart files exist and are non-empty.

---

## Limitations

- The dataset is a customer snapshot, not a dated event history. Survival is reconstructed from tenure.
- Churned MRR is revenue already associated with churned customers, not a forecast of next year's loss.
- ROI depends on assumed adoption, assumed relative churn reduction, assumed incentive cost and an assumed contribution margin.
- No campaign outcome data is available to validate the lift assumptions.

## License

MIT. See [LICENSE](LICENSE). The IBM sample dataset remains subject to its original public-sample terms; the MIT license covers the analysis code and documentation in this repository.
