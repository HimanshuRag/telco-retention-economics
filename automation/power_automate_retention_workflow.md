# Power Automate Retention Alert Workflow Spec

**Project:** Telco Retention Economics  
**Author:** Himanshu Raghav · [GitHub: HimanshuRag](https://github.com/HimanshuRag)

This is a design specification for an operational retention-alert workflow. It is not a deployed Power Automate solution. Trigger populations are grounded in the IBM Telco Customer Churn snapshot. Response times, incentive amounts and escalation rules are operating-design assumptions.

## 1. Purpose

Route active customers in the three modeled intervention pools to the right retention queue, with an SLA and an escalation tier, and monitor whether outreach is completed before the customer is lost.

The workflow does not decide that an intervention will cause the modeled churn reduction. It operationalizes the segments sized in the business case.

## 2. Trigger populations

Evaluate active customers only (`churn_flag = 0`). Eligibility flags are on `vw_fact_subscription`.

| Rule ID | Intervention | Trigger condition | Active customers in snapshot | Active MRR |
|---|---|---|---:|---:|
| RET-C | Fiber first-90-day onboarding | `eligible_intervention_c = 1`: fiber optic, tenure 0–3 months, Tech Support = No or Online Security = No | 98 | 7,737.15 |
| RET-B | Month-to-month to one-year upgrade | `eligible_intervention_b = 1` and not already assigned to RET-C: month-to-month, tenure 1–12, MonthlyCharges >= 70.35 | 168 assigned after de-duplication (247 standalone) | 13,853.80 assigned |
| RET-A | Electronic check to auto-pay | `eligible_intervention_a = 1` and not assigned to RET-C or RET-B | 1,118 assigned after de-duplication (1,294 standalone) | 81,666.25 assigned |

Priority when a customer matches more than one rule: **RET-C, then RET-B, then RET-A**. The union of eligible active customers is 1,384. Overlap is material: 51 active customers match all three rules.

A customer who has already churned is excluded. A customer already in an open retention case is not opened again.

## 3. Flow outline

```mermaid
flowchart TD
    S[Scheduled daily refresh<br/>or CRM customer update] --> Q[Read active customers<br/>from semantic model or CRM view]
    Q --> C{RET-C fiber<br/>onboarding?}
    C -->|Yes| QC[Onboarding queue]
    C -->|No| B{RET-B high-ARPU<br/>early-tenure MTM?}
    B -->|Yes| QB[Contract upgrade queue]
    B -->|No| A{RET-A electronic<br/>check?}
    A -->|Yes| QA[Auto-pay migration queue]
    A -->|No| X[No retention alert]
    QC --> T[Create CRM case and Teams alert]
    QB --> T
    QA --> T
    T --> SLA{SLA met?}
    SLA -->|Yes| M[Log outcome and close or nurture]
    SLA -->|No| E[Escalate by tier]
```

Recommended trigger: a scheduled cloud flow each business morning after the customer snapshot refresh, plus an optional Dataverse/CRM "customer updated" trigger for newly activated fiber customers. Use a concurrency control of 1 on case creation and a deduplication key of `customer_id + rule_id + open_case`.

## 4. CRM case and Teams alert

Each alert creates one CRM retention case and posts one Teams message to the owning queue channel.

**CRM case fields**

| Field | Content |
|---|---|
| Customer ID | `customer_id` |
| Rule ID | RET-A, RET-B or RET-C |
| Priority | From the SLA tier table |
| Monthly charges | `monthly_charges` |
| Contract | Contract name |
| Payment method | Payment method name |
| Tenure months | `tenure_months` |
| Offer | Approved offer for that rule |
| SLA due | Created time plus the first-response SLA |
| Status | New, In progress, Offer accepted, Offer declined, No contact, Escalated, Closed |

**Teams message content**

- Rule ID and intervention name
- Customer ID, tenure, contract, payment method, monthly charges
- Why the customer qualified, in one sentence
- SLA due time and owner queue
- Link to the CRM case

Do not post payment account numbers or other credentials. The source dataset has none; the workflow should not add them to a channel message.

## 5. SLA and escalation tiers

| Tier | Applies to | First response SLA | Escalation if untouched | Escalation owner |
|---|---|---|---|---|
| Tier 1 — Onboarding | RET-C, and any RET-B customer with tenure <= 3 | 1 business day | After 1 business day, raise to retention lead | Fiber onboarding lead |
| Tier 2 — High-value contract | RET-B not in Tier 1 | 2 business days | After 2 business days, raise to retention lead | Contract retention lead |
| Tier 3 — Payment migration | RET-A | 5 business days | After 5 business days, move to a weekly campaign batch and notify the payments operations owner | Payments operations |

Additional escalation:

- If the customer replies with a cancellation intent, escalate immediately to the save desk, regardless of tier.
- If two contact attempts fail, set status to No contact and schedule one final attempt before SLA breach closure.
- If monthly charges are at least 100, raise the case one tier. This threshold is an operating assumption, not a dataset rule.

## 6. Offer guardrails

Offers must match the business-case cost assumptions unless Finance approves a change.

| Rule | Offer | Modeled unit cost |
|---|---|---|
| RET-A | One-time bill credit for moving from electronic check to bank transfer or credit card auto-pay | 15 per adopter |
| RET-B | 10% monthly-charge discount for 12 months on a one-year contract | 10% of ARPU × 12, about 98.44 at the standalone eligible ARPU of 82.0304 |
| RET-C | First-90-day onboarding contact plus a Tech Support / Online Security bundle subsidy | 40 per enrolled customer |

Agents must not stack all three offers on one customer. The priority rule assigns one primary offer.

## 7. KPI monitoring

Track these weekly from CRM case outcomes, and reconcile the eligible pool monthly to the SQL outputs.

| KPI | Definition | Use |
|---|---|---|
| Eligible pool | Active customers matching each rule after priority assignment | Capacity planning |
| Alert coverage | Cases created / eligible customers | Detect missed triggers |
| SLA attainment | Cases with first response within SLA / cases created | Operating control |
| Contact rate | Cases with a completed conversation / cases created | Outreach quality |
| Offer acceptance | Accepted offers / contacted cases | Adoption proxy versus the scenario adoption rates |
| Migration or upgrade completion | Completed auto-pay, contract or bundle changes / accepted offers | Fulfillment |
| 90-day retention of treated customers | Treated customers still active after 90 days | Outcome, once history exists |
| Incentive cost per accepted offer | Sum of credits, discounts and subsidies / accepted offers | Cost control |
| Escalation rate | Escalated cases / cases created | Queue health |

Compare realized offer acceptance with the base adoption assumptions: A 40%, B 25%, C 60%. Those rates are BA modeling assumptions, not observed campaign results. The snapshot has no campaign history, so outcome KPIs cannot be back-tested on this dataset.

## 8. Failure handling

- If the daily refresh fails, do not send alerts from a stale file. Notify the analytics owner in Teams.
- If CRM case creation fails, retry twice, then write the customer ID to an exception list.
- If a customer matches a rule but is already marked churned in CRM, suppress the alert.
- Keep an audit column for the rule version so a later change to the high-ARPU threshold of 70.35 can be traced.

## 9. Controls

- One open case per customer.
- Priority RET-C > RET-B > RET-A.
- No automated outbound discount without the approved offer catalogue.
- Monthly reconciliation of case counts to `outputs/tables/intervention_portfolio_assignment.csv`.
