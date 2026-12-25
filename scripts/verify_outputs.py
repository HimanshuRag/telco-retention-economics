#!/usr/bin/env python3
"""One verification pass for the telco retention economics project.

Reruns the pipeline, checks SQL exports, reconciles README figures to the
exported tables and SQLite, and confirms the chart files exist.
"""
from __future__ import annotations

import sqlite3
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT / "outputs" / "tables"
CHARTS = ROOT / "outputs" / "charts"
DB = ROOT / "data" / "processed" / "telco_retention.db"
RAW = ROOT / "data" / "raw" / "WA_Fn-UseC_-Telco-Customer-Churn.csv"
README = ROOT / "README.md"

REQUIRED_SQL = [
    "01_data_quality_audit.sql",
    "02_mrr_revenue_at_risk.sql",
    "03_tenure_cohort_survival.sql",
    "04_contract_payment_friction.sql",
    "05_service_bundle_diagnostics.sql",
    "06_powerbi_star_schema_views.sql",
]

CHART_STEMS = [
    "01_mrr_at_risk_by_contract_payment",
    "02_tenure_churn_hazard_and_survival",
    "03_service_bundle_churn_drivers",
    "04_intervention_roi_and_sensitivity",
]

failures: list[str] = []
checks = 0


def check(condition: bool, message: str) -> None:
    global checks
    checks += 1
    if condition:
        print(f"PASS  {message}")
    else:
        print(f"FAIL  {message}")
        failures.append(message)


def fmt_int(value) -> str:
    return f"{int(value):,}"


def fmt_num(value, digits: int) -> str:
    return f"{float(value):,.{digits}f}"


def readme_has(text: str, needle: str, label: str) -> None:
    check(needle in text, f"README contains {label}: {needle}")


def main() -> int:
    py = sys.executable
    for script in ["scripts/download_data.py", "scripts/run_analysis.py"]:
        proc = subprocess.run([py, str(ROOT / script)], cwd=ROOT, capture_output=True, text=True)
        check(proc.returncode == 0, f"{script} exits 0")
        if proc.returncode != 0:
            print(proc.stdout)
            print(proc.stderr)

    raw = pd.read_csv(RAW, dtype=str)
    check(len(raw) == 7043, f"raw CSV has 7,043 data rows (found {len(raw)})")
    check(raw.shape[1] == 21, f"raw CSV has 21 columns (found {raw.shape[1]})")
    blank = raw["TotalCharges"].fillna("").str.strip().eq("")
    check(int(blank.sum()) == 11, f"raw CSV has 11 blank TotalCharges (found {int(blank.sum())})")
    check(
        set(raw.loc[blank, "tenure"].astype(int)) == {0},
        "every blank TotalCharges row has tenure = 0",
    )

    for name in REQUIRED_SQL:
        check((ROOT / "sql" / name).exists(), f"SQL file present: {name}")

    log = pd.read_csv(TABLES / "sql_execution_log.csv")
    check(len(log) > 0, "SQL execution log is non-empty")
    for name in REQUIRED_SQL:
        part = log[log["sql_file"] == name]
        check(len(part) > 0, f"{name} produced at least one export")
        check(bool((part["row_count"] > 0).all()), f"{name} exports are non-empty")

    for csv_path in sorted(TABLES.glob("*.csv")):
        frame = pd.read_csv(csv_path)
        check(len(frame) > 0, f"{csv_path.name} is non-empty ({len(frame)} rows)")

    conn = sqlite3.connect(DB)
    raw_rows = conn.execute("SELECT COUNT(*) FROM raw_telco").fetchone()[0]
    raw_cols = conn.execute("SELECT COUNT(*) FROM pragma_table_info('raw_telco')").fetchone()[0]
    staged = conn.execute("SELECT COUNT(*) FROM stg_customer").fetchone()[0]
    blank_sql = conn.execute(
        "SELECT COUNT(*) FROM stg_customer WHERE total_charges_imputed_flag = 1 AND tenure_months = 0"
    ).fetchone()[0]
    churned = conn.execute("SELECT SUM(churn_flag) FROM stg_customer").fetchone()[0]
    total_mrr = conn.execute("SELECT ROUND(SUM(monthly_charges), 2) FROM stg_customer").fetchone()[0]
    lost_mrr = conn.execute(
        "SELECT ROUND(SUM(CASE WHEN churn_flag = 1 THEN monthly_charges ELSE 0 END), 2) FROM stg_customer"
    ).fetchone()[0]
    fact_rows = conn.execute("SELECT COUNT(*) FROM vw_fact_subscription").fetchone()[0]
    conn.close()

    check(raw_rows == 7043 and raw_cols == 21, f"SQLite raw_telco is {raw_rows} x {raw_cols}")
    check(staged == 7043, f"SQLite stg_customer has {staged} rows")
    check(blank_sql == 11, f"SQLite confirms 11 blank TotalCharges at tenure 0 (found {blank_sql})")
    check(fact_rows == 7043, f"vw_fact_subscription has {fact_rows} rows")

    kpi = pd.read_csv(TABLES / "kpi_executive_summary.csv").iloc[0]
    check(int(kpi["customers"]) == raw_rows, "KPI customer count matches SQLite")
    check(int(kpi["churned_customers"]) == int(churned), "KPI churned customers match SQLite")
    check(abs(float(kpi["total_mrr"]) - float(total_mrr)) < 0.001, "KPI total MRR matches SQLite")
    check(abs(float(kpi["churned_mrr_lost"]) - float(lost_mrr)) < 0.001, "KPI churned MRR matches SQLite")

    dq = pd.read_csv(TABLES / "dq_summary.csv").iloc[0]
    check(int(dq["blank_total_charges"]) == 11, "DQ summary blank TotalCharges = 11")
    check(int(dq["blank_total_charges_and_tenure_zero"]) == 11, "DQ summary blanks at tenure 0 = 11")

    readme = README.read_text(encoding="utf-8")
    check("real public IBM Telco Customer Churn dataset" in readme, "README states the real public IBM dataset")
    check("BA modeling assumptions" in readme, "README labels ROI inputs as BA modeling assumptions")

    contract = pd.read_csv(TABLES / "mrr_by_contract.csv").set_index("contract")
    payment = pd.read_csv(TABLES / "mrr_by_payment_method.csv").set_index("payment_method")
    matrix = pd.read_csv(TABLES / "mrr_at_risk_by_contract_payment.csv")
    cell = matrix[(matrix["contract"] == "Month-to-month") & (matrix["payment_method"] == "Electronic check")].iloc[0]
    channel = pd.read_csv(TABLES / "payment_channel_summary.csv").set_index("payment_channel")
    internet = pd.read_csv(TABLES / "mrr_by_internet_service.csv").set_index("internet_service")
    life = pd.read_csv(TABLES / "tenure_survival_life_table.csv").set_index("tenure_month")
    surv_c = pd.read_csv(TABLES / "tenure_survival_by_contract.csv")
    drivers = pd.read_csv(TABLES / "service_bundle_churn_drivers.csv")
    bands = pd.read_csv(TABLES / "tenure_band_summary.csv").set_index("tenure_band")
    segments = pd.read_csv(TABLES / "intervention_segment_summary.csv").set_index("intervention_id")
    cases = pd.read_csv(TABLES / "intervention_business_case.csv")
    totals = pd.read_csv(TABLES / "intervention_portfolio_totals.csv").set_index("scenario")
    overlap = pd.read_csv(TABLES / "intervention_overlap.csv").iloc[0]
    assignment = pd.read_csv(TABLES / "intervention_portfolio_assignment.csv").set_index("intervention_id")
    sens = pd.read_csv(TABLES / "intervention_roi_sensitivity.csv")
    gap = pd.read_csv(TABLES / "internet_addon_gap.csv")

    expected = {
        "customers": fmt_int(kpi["customers"]),
        "active customers": fmt_int(kpi["active_customers"]),
        "churned customers": fmt_int(kpi["churned_customers"]),
        "churn rate": fmt_num(kpi["churn_rate_pct"], 4) + "%",
        "total MRR": fmt_num(kpi["total_mrr"], 2),
        "active MRR": fmt_num(kpi["active_mrr"], 2),
        "churned MRR lost": fmt_num(kpi["churned_mrr_lost"], 2),
        "churned ARR lost": fmt_num(kpi["churned_arr_lost"], 2),
        "share of MRR lost": fmt_num(kpi["pct_of_mrr_lost_to_churn"], 4) + "%",
        "MTM customers": fmt_int(contract.loc["Month-to-month", "customers"]),
        "MTM churn rate": fmt_num(contract.loc["Month-to-month", "churn_rate_pct"], 4) + "%",
        "MTM lost MRR": fmt_num(contract.loc["Month-to-month", "churned_mrr_lost"], 2),
        "MTM share of churned MRR": fmt_num(contract.loc["Month-to-month", "share_of_churned_mrr_pct"], 4) + "%",
        "one-year churn rate": fmt_num(contract.loc["One year", "churn_rate_pct"], 4) + "%",
        "two-year churn rate": fmt_num(contract.loc["Two year", "churn_rate_pct"], 4) + "%",
        "electronic check customers": fmt_int(payment.loc["Electronic check", "customers"]),
        "electronic check churn rate": fmt_num(payment.loc["Electronic check", "churn_rate_pct"], 4) + "%",
        "electronic check lost MRR": fmt_num(payment.loc["Electronic check", "churned_mrr_lost"], 2),
        "electronic check share": fmt_num(payment.loc["Electronic check", "share_of_churned_mrr_pct"], 4) + "%",
        "MTM electronic check customers": fmt_int(cell["customers"]),
        "MTM electronic check churn rate": fmt_num(cell["churn_rate_pct"], 4) + "%",
        "MTM electronic check lost MRR": fmt_num(cell["churned_mrr_lost"], 2),
        "MTM electronic check share": fmt_num(cell["share_of_churned_mrr_pct"], 4) + "%",
        "auto-pay churn rate": fmt_num(channel.loc["Auto-pay", "churn_rate_pct"], 4) + "%",
        "auto-pay customers": fmt_int(channel.loc["Auto-pay", "customers"]),
        "manual churn rate": fmt_num(channel.loc["Manual", "churn_rate_pct"], 4) + "%",
        "manual customers": fmt_int(channel.loc["Manual", "customers"]),
        "fiber lost MRR": fmt_num(internet.loc["Fiber optic", "churned_mrr_lost"], 2),
        "fiber share": fmt_num(internet.loc["Fiber optic", "share_of_churned_mrr_pct"], 4) + "%",
        "fiber churn rate": fmt_num(internet.loc["Fiber optic", "churn_rate_pct"], 4) + "%",
        "month 1 hazard": fmt_num(life.loc[1, "hazard_pct"], 4) + "%",
        "month 1 survival": fmt_num(life.loc[1, "survival_pct"], 4) + "%",
        "month 12 survival": fmt_num(life.loc[12, "survival_pct"], 4) + "%",
        "month 72 survival": fmt_num(life.loc[72, "survival_pct"], 4) + "%",
        "tenure 1-6 customers": fmt_int(bands.loc["1-6 months", "customers"]),
        "tenure 1-6 churn share": fmt_num(bands.loc["1-6 months", "snapshot_churn_share_pct"], 4) + "%",
        "tenure 49-72 churn share": fmt_num(bands.loc["49-72 months", "snapshot_churn_share_pct"], 4) + "%",
        "union eligible": fmt_int(overlap["union_eligible_active"]),
        "overlap A and B": fmt_int(overlap["overlap_a_and_b"]),
        "overlap A and C": fmt_int(overlap["overlap_a_and_c"]),
        "overlap B and C": fmt_int(overlap["overlap_b_and_c"]),
        "overlap all three": fmt_int(overlap["overlap_a_and_b_and_c"]),
        "total charges after treatment": fmt_num(dq["total_charges_after_imputation"], 1),
        "monthly charges of imputed rows": fmt_num(dq["monthly_charges_of_imputed_rows"], 2),
    }

    for contract_name, month in [("Month-to-month", 12), ("One year", 12), ("Two year", 12)]:
        row = surv_c[(surv_c["contract"] == contract_name) & (surv_c["tenure_month"] == month)].iloc[0]
        expected[f"{contract_name} survival month {month}"] = fmt_num(row["survival_pct"], 4) + "%"

    for service, status, label in [
        ("Online security", "No", "no online security churn"),
        ("Online security", "Yes", "online security churn"),
        ("Tech support", "No", "no tech support churn"),
        ("Tech support", "Yes", "tech support churn"),
    ]:
        row = drivers[(drivers["service"] == service) & (drivers["status"] == status)].iloc[0]
        expected[label] = fmt_num(row["churn_rate_pct"], 4) + "%"

    fiber_neither = gap[(gap["internet_service"] == "Fiber optic") & (gap["protection_bundle"] == "Neither support nor security")].iloc[0]
    fiber_both = gap[(gap["internet_service"] == "Fiber optic") & (gap["protection_bundle"] == "Both support and security")].iloc[0]
    expected["fiber neither customers"] = fmt_int(fiber_neither["customers"])
    expected["fiber neither churn"] = fmt_num(fiber_neither["churn_rate_pct"], 4) + "%"
    expected["fiber neither lost MRR"] = fmt_num(fiber_neither["churned_mrr_lost"], 2)
    expected["fiber both customers"] = fmt_int(fiber_both["customers"])
    expected["fiber both churn"] = fmt_num(fiber_both["churn_rate_pct"], 4) + "%"

    for iid in ["A", "B", "C"]:
        expected[f"{iid} segment customers"] = fmt_int(segments.loc[iid, "segment_customers"])
        expected[f"{iid} eligible active"] = fmt_int(segments.loc[iid, "eligible_active_customers"])
        expected[f"{iid} baseline churn"] = fmt_num(segments.loc[iid, "baseline_churn_rate_pct"], 4) + "%"
        expected[f"{iid} eligible MRR"] = fmt_num(segments.loc[iid, "eligible_active_mrr"], 2)
        expected[f"{iid} eligible ARPU"] = fmt_num(segments.loc[iid, "eligible_active_arpu"], 4)
        expected[f"{iid} assigned"] = fmt_int(assignment.loc[iid, "assigned_active_customers"])

    for _, row in cases[cases["scope"] == "standalone"].iterrows():
        prefix = f"standalone {row['intervention_id']} {row['scenario']}"
        expected[prefix + " adopters"] = fmt_num(row["adopters"], 4)
        expected[prefix + " avoided"] = fmt_num(row["avoided_churners"], 4)
        expected[prefix + " ARR"] = fmt_num(row["annual_arr_saved"], 2)
        expected[prefix + " cost"] = fmt_num(row["program_cost"], 2)
        expected[prefix + " net"] = fmt_num(row["net_benefit"], 2)
        expected[prefix + " ROI"] = fmt_num(row["roi_pct"], 2)
        expected[prefix + " payback"] = fmt_num(row["payback_months"], 2)

    for scenario in ["conservative", "base", "upside"]:
        row = totals.loc[scenario]
        expected[f"portfolio {scenario} avoided"] = fmt_num(row["avoided_churners"], 4)
        expected[f"portfolio {scenario} ARR"] = fmt_num(row["annual_arr_saved"], 2)
        expected[f"portfolio {scenario} cost"] = fmt_num(row["program_cost"], 2)
        expected[f"portfolio {scenario} net"] = fmt_num(row["net_benefit"], 2)
        expected[f"portfolio {scenario} ROI"] = fmt_num(row["roi_pct"], 2)
        expected[f"portfolio {scenario} payback"] = fmt_num(row["payback_months"], 2)

    haircut = sens[sens["scenario"] == "base_with_50pct_propensity_haircut"]
    for _, row in haircut.iterrows():
        expected[f"haircut {row['intervention_id']} ROI"] = fmt_num(row["roi_pct"], 2)
        expected[f"haircut {row['intervention_id']} net"] = fmt_num(row["net_benefit"], 2)
        expected[f"haircut {row['intervention_id']} payback"] = fmt_num(row["payback_months"], 2)

    for label, needle in expected.items():
        readme_has(readme, needle, label)

    for stem in CHART_STEMS:
        for ext in [".png", ".svg"]:
            path = CHARTS / f"{stem}{ext}"
            check(path.exists() and path.stat().st_size > 1000, f"chart exists and is non-empty: {path.name}")

    print()
    print(f"Checks run: {checks}")
    print(f"Failures: {len(failures)}")
    if failures:
        for item in failures:
            print(f" - {item}")
        return 1
    print("VERIFICATION PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
