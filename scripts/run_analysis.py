#!/usr/bin/env python3
"""ETL, SQL analytics, retention business case and executive charts.

Loads the real IBM Telco Customer Churn CSV into SQLite, runs the modular SQL
suite, exports result tables, builds a three-intervention ROI business case,
and writes four executive charts as PNG and SVG.
"""
from __future__ import annotations

import csv
import json
import sqlite3
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.ticker import FuncFormatter

ROOT = Path(__file__).resolve().parents[1]
RAW_PATH = ROOT / "data" / "raw" / "WA_Fn-UseC_-Telco-Customer-Churn.csv"
DB_PATH = ROOT / "data" / "processed" / "telco_retention.db"
SQL_DIR = ROOT / "sql"
TABLE_DIR = ROOT / "outputs" / "tables"
CHART_DIR = ROOT / "outputs" / "charts"

SQL_FILES = [
    "01_data_quality_audit.sql",
    "02_mrr_revenue_at_risk.sql",
    "03_tenure_cohort_survival.sql",
    "04_contract_payment_friction.sql",
    "05_service_bundle_diagnostics.sql",
    "06_powerbi_star_schema_views.sql",
]

# ---------------------------------------------------------------------------
# BA modeling assumptions for the intervention ROI model.
# These are NOT fields in the IBM dataset. They are explicit planning
# assumptions used to translate observed segment volumes and MRR into a
# retention business case.
# ---------------------------------------------------------------------------
CONTRIBUTION_MARGIN = 0.60  # share of retained subscription revenue treated as contribution
HORIZON_MONTHS = 12

ASSUMPTIONS = {
    "A": {
        "name": "Electronic-check to auto-pay migration incentive",
        "cost_type": "one_time_credit",
        "unit_incentive_cost": 15.0,  # one-time bill credit per adopting customer, currency units
        "scenarios": {
            "conservative": {"adoption_rate": 0.25, "relative_churn_reduction": 0.10},
            "base": {"adoption_rate": 0.40, "relative_churn_reduction": 0.18},
            "upside": {"adoption_rate": 0.55, "relative_churn_reduction": 0.25},
        },
    },
    "B": {
        "name": "Month-to-month to one-year upgrade for high-ARPU early-tenure customers",
        "cost_type": "term_discount",
        "discount_rate": 0.10,  # monthly-charge discount for 12 months, applied to every adopter
        "scenarios": {
            "conservative": {"adoption_rate": 0.15, "relative_churn_reduction": 0.20},
            "base": {"adoption_rate": 0.25, "relative_churn_reduction": 0.30},
            "upside": {"adoption_rate": 0.35, "relative_churn_reduction": 0.40},
        },
    },
    "C": {
        "name": "Fiber-optic first-90-day onboarding and Tech Support / Online Security bundle",
        "cost_type": "onboarding_bundle",
        "unit_incentive_cost": 40.0,  # outreach + 3-month support-bundle subsidy per enrolled customer
        "scenarios": {
            "conservative": {"adoption_rate": 0.40, "relative_churn_reduction": 0.12},
            "base": {"adoption_rate": 0.60, "relative_churn_reduction": 0.20},
            "upside": {"adoption_rate": 0.75, "relative_churn_reduction": 0.30},
        },
    },
}

# Portfolio priority avoids double-counting customers eligible for more than one offer.
# C first (time-critical onboarding window), then B (contract structure), then A.
PORTFOLIO_PRIORITY = ["C", "B", "A"]

NAVY = "#1B3A4B"
TEAL = "#0F6E6B"
CORAL = "#C4513A"
GOLD = "#C48A2A"
SLATE = "#5C6B73"
LIGHT = "#E6EEF0"
INK = "#1A1A1A"


def split_sql_statements(script: str) -> list[tuple[str | None, str]]:
    """Split a SQL script into statements, attaching the nearest preceding export marker."""
    statements: list[tuple[str | None, str]] = []
    buf: list[str] = []
    pending_export: str | None = None
    current_export: str | None = None
    for line in script.splitlines():
        stripped = line.strip()
        if stripped.lower().startswith("-- export:"):
            pending_export = stripped.split(":", 1)[1].strip()
            continue
        if not buf and stripped.startswith("--"):
            continue
        if not buf and stripped == "":
            continue
        if not buf and pending_export is not None:
            current_export = pending_export
            pending_export = None
        buf.append(line)
        candidate = "\n".join(buf)
        if sqlite3.complete_statement(candidate):
            sql = candidate.strip()
            if sql and sql != ";":
                statements.append((current_export, sql))
            buf = []
            current_export = None
    tail = "\n".join(buf).strip()
    if tail:
        raise ValueError(f"Incomplete SQL statement: {tail[:120]}")
    return statements


def load_raw(conn: sqlite3.Connection) -> int:
    with RAW_PATH.open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.reader(fh)
        header = next(reader)
        rows = list(reader)
    if len(rows) != 7043 or len(header) != 21:
        raise SystemExit(f"Dataset shape check failed: {len(rows)} rows x {len(header)} columns")
    conn.execute("DROP TABLE IF EXISTS raw_telco")
    cols = ", ".join(f'"{c}" TEXT' for c in header)
    conn.execute(f"CREATE TABLE raw_telco ({cols})")
    placeholders = ", ".join("?" for _ in header)
    conn.executemany(f"INSERT INTO raw_telco VALUES ({placeholders})", rows)
    conn.commit()
    return len(rows)


def run_sql_suite(conn: sqlite3.Connection) -> dict[str, pd.DataFrame]:
    exported: dict[str, pd.DataFrame] = {}
    log_rows = []
    for filename in SQL_FILES:
        script = (SQL_DIR / filename).read_text(encoding="utf-8")
        for export_name, statement in split_sql_statements(script):
            cur = conn.execute(statement)
            if export_name:
                frame = pd.DataFrame(cur.fetchall(), columns=[d[0] for d in cur.description])
                if frame.empty:
                    raise SystemExit(f"Export {export_name} from {filename} returned no rows")
                exported[export_name] = frame
                frame.to_csv(TABLE_DIR / f"{export_name}.csv", index=False)
                log_rows.append(
                    {
                        "sql_file": filename,
                        "export_name": export_name,
                        "row_count": len(frame),
                        "column_count": frame.shape[1],
                    }
                )
        conn.commit()
    log = pd.DataFrame(log_rows)
    log.to_csv(TABLE_DIR / "sql_execution_log.csv", index=False)
    exported["sql_execution_log"] = log
    return exported


def _unit_cost(intervention_id: str, arpu: float) -> float:
    spec = ASSUMPTIONS[intervention_id]
    if spec["cost_type"] == "term_discount":
        return arpu * spec["discount_rate"] * HORIZON_MONTHS
    return float(spec["unit_incentive_cost"])


def evaluate_case(
    intervention_id: str,
    scope: str,
    eligible_active: int,
    baseline_churn_rate: float,
    arpu: float,
    scenario: str,
    adoption_rate: float,
    relative_reduction: float,
    propensity_haircut: float = 0.0,
) -> dict:
    effective_baseline = baseline_churn_rate * (1.0 - propensity_haircut)
    adopters = eligible_active * adoption_rate
    avoided = adopters * effective_baseline * relative_reduction
    mrr_saved = avoided * arpu
    arr_saved = mrr_saved * HORIZON_MONTHS
    unit_cost = _unit_cost(intervention_id, arpu)
    program_cost = adopters * unit_cost
    contribution_saved = arr_saved * CONTRIBUTION_MARGIN
    net_benefit = contribution_saved - program_cost
    roi_pct = (net_benefit / program_cost * 100.0) if program_cost else np.nan
    monthly_contribution = contribution_saved / HORIZON_MONTHS
    payback = (program_cost / monthly_contribution) if monthly_contribution else np.nan
    return {
        "intervention_id": intervention_id,
        "intervention_name": ASSUMPTIONS[intervention_id]["name"],
        "scope": scope,
        "scenario": scenario,
        "eligible_active_customers": int(eligible_active),
        "baseline_churn_rate": round(baseline_churn_rate, 6),
        "propensity_haircut": propensity_haircut,
        "effective_baseline_churn_rate": round(effective_baseline, 6),
        "eligible_active_arpu": round(arpu, 4),
        "adoption_rate": adoption_rate,
        "relative_churn_reduction": relative_reduction,
        "adopters": round(adopters, 4),
        "avoided_churners": round(avoided, 4),
        "monthly_mrr_saved": round(mrr_saved, 2),
        "annual_arr_saved": round(arr_saved, 2),
        "unit_incentive_cost": round(unit_cost, 4),
        "program_cost": round(program_cost, 2),
        "contribution_margin_assumption": CONTRIBUTION_MARGIN,
        "annual_contribution_saved": round(contribution_saved, 2),
        "net_benefit": round(net_benefit, 2),
        "roi_pct": round(roi_pct, 2),
        "payback_months": round(payback, 2),
    }


def segment_stats(frame: pd.DataFrame, segment_col: str) -> dict:
    seg = frame[frame[segment_col] == 1]
    active = seg[seg["churn_flag"] == 0]
    return {
        "segment_customers": int(len(seg)),
        "eligible_active_customers": int(len(active)),
        "churned_customers": int(seg["churn_flag"].sum()),
        "baseline_churn_rate": float(seg["churn_flag"].mean()) if len(seg) else 0.0,
        "eligible_active_mrr": float(active["monthly_charges"].sum()) if len(active) else 0.0,
        "eligible_active_arpu": float(active["monthly_charges"].mean()) if len(active) else 0.0,
        "churned_mrr_lost": float(seg.loc[seg["churn_flag"] == 1, "monthly_charges"].sum()),
    }


def build_business_case(eligibility: pd.DataFrame) -> dict[str, pd.DataFrame]:
    eligibility = eligibility.copy()
    for col in [
        "monthly_charges", "churn_flag", "in_segment_a", "in_segment_b", "in_segment_c",
        "eligible_active_a", "eligible_active_b", "eligible_active_c",
    ]:
        eligibility[col] = pd.to_numeric(eligibility[col])

    segment_rows = []
    standalone_stats = {}
    for iid, seg_col, act_col in [
        ("A", "in_segment_a", "eligible_active_a"),
        ("B", "in_segment_b", "eligible_active_b"),
        ("C", "in_segment_c", "eligible_active_c"),
    ]:
        stats = segment_stats(eligibility, seg_col)
        standalone_stats[iid] = stats
        segment_rows.append(
            {
                "intervention_id": iid,
                "intervention_name": ASSUMPTIONS[iid]["name"],
                "segment_customers": stats["segment_customers"],
                "eligible_active_customers": stats["eligible_active_customers"],
                "churned_customers": stats["churned_customers"],
                "baseline_churn_rate_pct": round(100 * stats["baseline_churn_rate"], 4),
                "eligible_active_mrr": round(stats["eligible_active_mrr"], 2),
                "eligible_active_arpu": round(stats["eligible_active_arpu"], 4),
                "churned_mrr_lost": round(stats["churned_mrr_lost"], 2),
            }
        )

    # Assign each active customer to at most one intervention.
    active_mask = eligibility["churn_flag"] == 0
    assigned = pd.Series(index=eligibility.index, dtype="object")
    remaining = active_mask.copy()
    for iid in PORTFOLIO_PRIORITY:
        col = {"A": "eligible_active_a", "B": "eligible_active_b", "C": "eligible_active_c"}[iid]
        take = remaining & (eligibility[col] == 1)
        assigned.loc[take] = iid
        remaining = remaining & ~take
    eligibility["portfolio_assignment"] = assigned

    overlap = {
        "eligible_active_a": int(eligibility["eligible_active_a"].sum()),
        "eligible_active_b": int(eligibility["eligible_active_b"].sum()),
        "eligible_active_c": int(eligibility["eligible_active_c"].sum()),
        "overlap_a_and_b": int(((eligibility["eligible_active_a"] == 1) & (eligibility["eligible_active_b"] == 1)).sum()),
        "overlap_a_and_c": int(((eligibility["eligible_active_a"] == 1) & (eligibility["eligible_active_c"] == 1)).sum()),
        "overlap_b_and_c": int(((eligibility["eligible_active_b"] == 1) & (eligibility["eligible_active_c"] == 1)).sum()),
        "overlap_a_and_b_and_c": int(
            (
                (eligibility["eligible_active_a"] == 1)
                & (eligibility["eligible_active_b"] == 1)
                & (eligibility["eligible_active_c"] == 1)
            ).sum()
        ),
        "union_eligible_active": int(
            (
                (eligibility["eligible_active_a"] == 1)
                | (eligibility["eligible_active_b"] == 1)
                | (eligibility["eligible_active_c"] == 1)
            ).sum()
        ),
    }
    overlap_df = pd.DataFrame([overlap])

    portfolio_rows = []
    portfolio_stats = {}
    for iid in ["A", "B", "C"]:
        part = eligibility[eligibility["portfolio_assignment"] == iid]
        portfolio_stats[iid] = {
            "eligible_active_customers": int(len(part)),
            "eligible_active_arpu": float(part["monthly_charges"].mean()) if len(part) else 0.0,
            "eligible_active_mrr": float(part["monthly_charges"].sum()) if len(part) else 0.0,
            "baseline_churn_rate": standalone_stats[iid]["baseline_churn_rate"],
        }
        portfolio_rows.append(
            {
                "intervention_id": iid,
                "portfolio_priority": PORTFOLIO_PRIORITY.index(iid) + 1,
                "assigned_active_customers": portfolio_stats[iid]["eligible_active_customers"],
                "assigned_active_mrr": round(portfolio_stats[iid]["eligible_active_mrr"], 2),
                "assigned_active_arpu": round(portfolio_stats[iid]["eligible_active_arpu"], 4),
                "baseline_churn_rate_pct_from_full_segment": round(100 * portfolio_stats[iid]["baseline_churn_rate"], 4),
                "standalone_eligible_active_customers": standalone_stats[iid]["eligible_active_customers"],
            }
        )

    case_rows = []
    for scope, stats_map in [("standalone", standalone_stats), ("portfolio_deduplicated", portfolio_stats)]:
        for iid in ["A", "B", "C"]:
            st = stats_map[iid]
            for scenario, params in ASSUMPTIONS[iid]["scenarios"].items():
                case_rows.append(
                    evaluate_case(
                        iid,
                        scope,
                        st["eligible_active_customers"],
                        st["baseline_churn_rate"],
                        st["eligible_active_arpu"],
                        scenario,
                        params["adoption_rate"],
                        params["relative_churn_reduction"],
                    )
                )
    cases = pd.DataFrame(case_rows)

    # Portfolio totals by scenario, de-duplicated scope.
    totals = []
    dedup = cases[cases["scope"] == "portfolio_deduplicated"]
    for scenario in ["conservative", "base", "upside"]:
        part = dedup[dedup["scenario"] == scenario]
        cost = part["program_cost"].sum()
        contrib = part["annual_contribution_saved"].sum()
        net = contrib - cost
        totals.append(
            {
                "scope": "portfolio_deduplicated",
                "scenario": scenario,
                "assigned_active_customers": int(part["eligible_active_customers"].sum()),
                "adopters": round(part["adopters"].sum(), 4),
                "avoided_churners": round(part["avoided_churners"].sum(), 4),
                "monthly_mrr_saved": round(part["monthly_mrr_saved"].sum(), 2),
                "annual_arr_saved": round(part["annual_arr_saved"].sum(), 2),
                "program_cost": round(cost, 2),
                "annual_contribution_saved": round(contrib, 2),
                "net_benefit": round(net, 2),
                "roi_pct": round(net / cost * 100.0, 2),
                "payback_months": round(cost / (contrib / HORIZON_MONTHS), 2),
            }
        )
    totals_df = pd.DataFrame(totals)

    # Sensitivity: base adoption, vary relative churn reduction; plus 50% propensity haircut at base.
    sens_rows = []
    for iid in ["A", "B", "C"]:
        st = standalone_stats[iid]
        base_adoption = ASSUMPTIONS[iid]["scenarios"]["base"]["adoption_rate"]
        for reduction in [0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40]:
            row = evaluate_case(
                iid, "standalone", st["eligible_active_customers"], st["baseline_churn_rate"],
                st["eligible_active_arpu"], "sensitivity", base_adoption, reduction,
            )
            sens_rows.append(row)
        haircut = evaluate_case(
            iid, "standalone", st["eligible_active_customers"], st["baseline_churn_rate"],
            st["eligible_active_arpu"], "base_with_50pct_propensity_haircut",
            base_adoption, ASSUMPTIONS[iid]["scenarios"]["base"]["relative_churn_reduction"],
            propensity_haircut=0.50,
        )
        sens_rows.append(haircut)
    sensitivity = pd.DataFrame(sens_rows)

    assumptions_rows = []
    for iid, spec in ASSUMPTIONS.items():
        for scenario, params in spec["scenarios"].items():
            assumptions_rows.append(
                {
                    "intervention_id": iid,
                    "intervention_name": spec["name"],
                    "scenario": scenario,
                    "adoption_rate": params["adoption_rate"],
                    "relative_churn_reduction": params["relative_churn_reduction"],
                    "cost_type": spec["cost_type"],
                    "unit_incentive_cost": spec.get("unit_incentive_cost", ""),
                    "discount_rate": spec.get("discount_rate", ""),
                    "contribution_margin": CONTRIBUTION_MARGIN,
                    "horizon_months": HORIZON_MONTHS,
                    "assumption_source": "BA modeling assumption, not present in the IBM Telco Customer Churn dataset",
                }
            )
    assumptions_df = pd.DataFrame(assumptions_rows)

    outputs = {
        "intervention_segment_summary": pd.DataFrame(segment_rows),
        "intervention_overlap": overlap_df,
        "intervention_portfolio_assignment": pd.DataFrame(portfolio_rows),
        "intervention_business_case": cases,
        "intervention_portfolio_totals": totals_df,
        "intervention_roi_sensitivity": sensitivity,
        "intervention_assumptions": assumptions_df,
    }
    for name, frame in outputs.items():
        frame.to_csv(TABLE_DIR / f"{name}.csv", index=False)
    return outputs


def _style_axes(ax) -> None:
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#C5CED3")
    ax.spines["bottom"].set_color("#C5CED3")
    ax.tick_params(colors=INK, labelsize=9)
    ax.grid(axis="y", color="#E3E8EB", linewidth=0.8)
    ax.set_axisbelow(True)


def save_chart(fig: plt.Figure, stem: str) -> None:
    fig.savefig(CHART_DIR / f"{stem}.png", dpi=200, bbox_inches="tight", facecolor="white")
    fig.savefig(CHART_DIR / f"{stem}.svg", bbox_inches="tight", facecolor="white")
    plt.close(fig)


def chart_mrr(matrix: pd.DataFrame) -> None:
    df = matrix.copy()
    contracts = ["Month-to-month", "One year", "Two year"]
    payments = [
        "Electronic check",
        "Mailed check",
        "Bank transfer (automatic)",
        "Credit card (automatic)",
    ]
    labels = []
    lost = []
    active = []
    rates = []
    short_pay = {
        "Electronic check": "Electronic check",
        "Mailed check": "Mailed check",
        "Bank transfer (automatic)": "Bank transfer (automatic)",
        "Credit card (automatic)": "Credit card (automatic)",
    }
    for contract in contracts:
        for payment in payments:
            row = df[(df["contract"] == contract) & (df["payment_method"] == payment)].iloc[0]
            labels.append(f"{contract}   |   {short_pay[payment]}")
            lost.append(float(row["churned_mrr_lost"]))
            active.append(float(row["active_mrr"]))
            rates.append(float(row["churn_rate_pct"]))

    fig, ax = plt.subplots(figsize=(12.6, 7.4))
    y = np.arange(len(labels))[::-1]
    ax.barh(y, active, color=TEAL, height=0.68, label="Active customer MRR")
    ax.barh(y, lost, left=active, color=CORAL, height=0.68, label="Churned customer MRR (lost)")
    for yi, a, l, r in zip(y, active, lost, rates):
        ax.text(a + l + 1500, yi, f"{r:.1f}% churn", va="center", ha="left", fontsize=8.5, color=NAVY)
    ax.set_yticks(y)
    ax.set_yticklabels(labels, fontsize=9)
    ax.set_xlabel("Monthly recurring revenue")
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v/1000:.0f}k"))
    ax.set_xlim(0, max(a + l for a, l in zip(active, lost)) * 1.22)
    ax.set_title(
        "MRR by contract and payment method\nLabels show the snapshot churn rate; coral is MRR of customers who have already churned",
        loc="left", fontsize=13, color=NAVY, pad=12,
    )
    _style_axes(ax)
    ax.grid(axis="x", color="#E3E8EB", linewidth=0.8)
    ax.grid(axis="y", visible=False)
    ax.legend(frameon=False, loc="lower right")
    fig.text(
        0.01, -0.02,
        "Source: IBM Telco Customer Churn dataset, 7,043 customers. MRR = MonthlyCharges. Lost MRR is historical snapshot churn, not a forecast.",
        fontsize=8, color=SLATE,
    )
    save_chart(fig, "01_mrr_at_risk_by_contract_payment")


def chart_survival(life: pd.DataFrame, by_contract: pd.DataFrame) -> None:
    life = life.copy()
    fig, ax = plt.subplots(figsize=(12.4, 6.6))
    ax.plot(life["tenure_month"], life["survival_pct"], color=NAVY, linewidth=2.4, label="Survival, all customers")
    colors = {"Month-to-month": CORAL, "One year": GOLD, "Two year": TEAL}
    # Contract survival is plotted at every tenure month from the life table.
    ax2 = ax.twinx()
    ax2.bar(life["tenure_month"], life["hazard_pct"], color="#D7E3E6", width=0.85, label="Monthly hazard, all customers", zorder=0)
    ax.set_zorder(ax2.get_zorder() + 1)
    ax.patch.set_visible(False)

    for contract, color in colors.items():
        part = by_contract[by_contract["contract"] == contract]
        ax.plot(
            part["tenure_month"], part["survival_pct"],
            color=color, linewidth=1.8, label=f"Survival, {contract}",
        )

    ax.set_xlabel("Tenure (months)")
    ax.set_ylabel("Estimated survival (%)")
    ax2.set_ylabel("Monthly churn hazard (%)")
    ax.set_xlim(0, 72)
    ax.set_ylim(0, 105)
    ax2.set_ylim(0, max(12, float(life["hazard_pct"].max()) * 1.8))
    ax.set_title(
        "Tenure churn hazard and survival\nLife-table reconstruction from snapshot tenure; early months carry the highest hazard",
        loc="left", fontsize=13, color=NAVY, pad=12,
    )
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, frameon=False, loc="center right", fontsize=8)
    _style_axes(ax)
    ax2.spines["top"].set_visible(False)
    ax2.tick_params(colors=INK, labelsize=9)
    fig.text(
        0.01, -0.02,
        "Survival is a Kaplan-Meier style reconstruction: churned customers are events at their tenure, active customers are censored. Stationary intake is assumed.",
        fontsize=8, color=SLATE,
    )
    save_chart(fig, "02_tenure_churn_hazard_and_survival")


def chart_services(drivers: pd.DataFrame) -> None:
    df = drivers.copy()
    df = df[df["status"].isin(["Yes", "No"])].copy()
    pivot = df.pivot(index="service", columns="status", values="churn_rate_pct")
    order = (pivot["No"] - pivot["Yes"]).sort_values(ascending=True).index.tolist()
    pivot = pivot.loc[order]

    fig, ax = plt.subplots(figsize=(11.6, 6.4))
    y = np.arange(len(pivot))
    h = 0.36
    ax.barh(y + h / 2, pivot["No"], height=h, color=CORAL, label="Add-on not subscribed")
    ax.barh(y - h / 2, pivot["Yes"], height=h, color=TEAL, label="Add-on subscribed")
    for i, service in enumerate(pivot.index):
        no_v = float(pivot.loc[service, "No"])
        yes_v = float(pivot.loc[service, "Yes"])
        ax.text(no_v + 0.6, i + h / 2, f"{no_v:.1f}%", va="center", fontsize=8, color=INK)
        ax.text(yes_v + 0.6, i - h / 2, f"{yes_v:.1f}%", va="center", fontsize=8, color=INK)
    ax.set_yticks(y)
    ax.set_yticklabels(pivot.index)
    ax.set_xlabel("Snapshot churn rate (%)")
    ax.set_xlim(0, max(float(pivot["No"].max()), float(pivot["Yes"].max())) + 8)
    ax.set_title(
        "Service add-ons and churn among internet customers\nSupport and security gaps show a wider churn gap than streaming add-ons",
        loc="left", fontsize=13, color=NAVY, pad=12,
    )
    ax.legend(frameon=False, loc="lower right")
    _style_axes(ax)
    ax.grid(axis="x", color="#E3E8EB", linewidth=0.8)
    ax.grid(axis="y", visible=False)
    fig.text(
        0.01, -0.02,
        "Internet customers only (DSL and fiber). Association is observational and is not evidence that the add-on itself causes retention.",
        fontsize=8, color=SLATE,
    )
    save_chart(fig, "03_service_bundle_churn_drivers")


def chart_roi(cases: pd.DataFrame, sensitivity: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(13.6, 6.4), gridspec_kw={"width_ratios": [1.05, 1]})
    ax = axes[0]
    standalone = cases[cases["scope"] == "standalone"]
    scenarios = ["conservative", "base", "upside"]
    ids = ["A", "B", "C"]
    x = np.arange(len(ids))
    width = 0.24
    colors = {"conservative": SLATE, "base": TEAL, "upside": GOLD}
    for i, scenario in enumerate(scenarios):
        vals = [
            float(standalone[(standalone["intervention_id"] == iid) & (standalone["scenario"] == scenario)]["roi_pct"].iloc[0])
            for iid in ids
        ]
        bars = ax.bar(x + (i - 1) * width, vals, width=width, color=colors[scenario], label=scenario.capitalize())
        for bar, val in zip(bars, vals):
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                bar.get_height() + (8 if val >= 0 else -14),
                f"{val:.0f}%",
                ha="center", va="bottom" if val >= 0 else "top", fontsize=8, color=INK,
            )
    ax.axhline(0, color="#8A979E", linewidth=0.8)
    ax.set_xticks(x)
    ax.set_xticklabels(["A  Auto-pay\nmigration", "B  One-year\nupgrade", "C  Fiber\nonboarding"])
    ax.set_ylabel("ROI (%)")
    ax.set_title("Standalone intervention ROI by scenario", loc="left", fontsize=12, color=NAVY)
    ax.legend(frameon=False, ncol=3, loc="upper left")
    _style_axes(ax)
    ymin = min(0, float(standalone["roi_pct"].min()) * 1.25)
    ymax = float(standalone["roi_pct"].max()) * 1.28
    ax.set_ylim(ymin, ymax)

    ax = axes[1]
    sens = sensitivity[sensitivity["scenario"] == "sensitivity"]
    palette = {"A": TEAL, "B": CORAL, "C": NAVY}
    names = {"A": "A  Auto-pay migration", "B": "B  One-year upgrade", "C": "C  Fiber onboarding"}
    for iid in ids:
        part = sens[sens["intervention_id"] == iid].sort_values("relative_churn_reduction")
        ax.plot(
            part["relative_churn_reduction"] * 100,
            part["roi_pct"],
            marker="o", color=palette[iid], linewidth=2, label=names[iid],
        )
    ax.axhline(0, color="#8A979E", linewidth=0.8, linestyle="--")
    ax.set_xlabel("Assumed relative churn reduction among adopters (%)")
    ax.set_ylabel("ROI (%)")
    ax.set_title("Sensitivity at each intervention's base adoption", loc="left", fontsize=12, color=NAVY)
    ax.legend(frameon=False, loc="upper left", fontsize=8)
    _style_axes(ax)

    fig.suptitle(
        "Retention intervention ROI and sensitivity",
        fontsize=14, color=NAVY, x=0.01, ha="left",
    )
    fig.text(
        0.01, -0.03,
        "ROI uses contribution margin of 60% on annual revenue saved, minus incentive cost. Adoption, lift, incentive cost and margin are BA modeling assumptions, not dataset fields.",
        fontsize=8, color=SLATE,
    )
    fig.tight_layout(rect=(0, 0.02, 1, 0.94))
    save_chart(fig, "04_intervention_roi_and_sensitivity")


def main() -> None:
    TABLE_DIR.mkdir(parents=True, exist_ok=True)
    CHART_DIR.mkdir(parents=True, exist_ok=True)
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not RAW_PATH.exists():
        raise SystemExit(f"Missing raw dataset: {RAW_PATH}. Run scripts/download_data.py first.")

    if DB_PATH.exists():
        DB_PATH.unlink()
    conn = sqlite3.connect(DB_PATH)
    try:
        loaded = load_raw(conn)
        exported = run_sql_suite(conn)
    finally:
        conn.close()

    case_outputs = build_business_case(exported["intervention_customer_eligibility"])
    chart_mrr(exported["mrr_at_risk_by_contract_payment"])
    chart_survival(exported["tenure_survival_life_table"], exported["tenure_survival_by_contract"])
    chart_services(exported["service_bundle_churn_drivers"])
    chart_roi(case_outputs["intervention_business_case"], case_outputs["intervention_roi_sensitivity"])

    summary = {
        "raw_rows_loaded": loaded,
        "sql_exports": int(len(exported["sql_execution_log"])),
        "database": str(DB_PATH.relative_to(ROOT)),
    }
    (TABLE_DIR / "pipeline_run_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"Loaded {loaded} raw rows into {DB_PATH}")
    print(f"SQL exports: {len(exported['sql_execution_log'])}")
    print("Business case and charts written.")


if __name__ == "__main__":
    main()
