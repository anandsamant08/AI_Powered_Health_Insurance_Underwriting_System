"""
dashboard_data.py
=================
Generates the Dashboard Dataset (Output 1) suitable for Streamlit rendering.

This module aggregates data from the LR dataset, LLM analysis results, and
RAG enrollment data to produce a flat, analytics-ready DataFrame with one
row per policy.

Columns produced:
  - Policy identifiers + customer metadata
  - Demographic insights (avg age, gender mix, emp-dep ratio, married ratio)
  - Claim trends (LR, incurred claims, claim count, burn cost)
  - Risk score + risk category
  - Premium projection (existing vs recommended, delta)
  - Anomaly flags + anomaly reasons
  - Preventive recommendations
  - Predicted claim cost with / without preventive
  - Estimated savings
  - Rule bucket (preventive / referral / STP)
  - Trend indicators (age increase trend, emp-dep ratio trend, marital ratio trend)
"""

import logging
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


class DashboardDataBuilder:
    """
    Constructs a single-row-per-policy analytics DataFrame for the dashboard.
    """

    def __init__(
        self,
        lr_df: pd.DataFrame,
        renewal_results: List[Dict[str, Any]],
        claims_results: List[Dict[str, Any]],
        rag_datasets: Optional[Dict] = None,
    ):
        self.lr_df = lr_df.copy()
        self.renewal_results = renewal_results
        self.claims_results = claims_results
        self.rag = rag_datasets or {}

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def build(self) -> pd.DataFrame:
        """Build and return the dashboard-ready DataFrame."""
        logger.info("Building dashboard dataset…")

        # Start with LR base
        base = self.lr_df.copy()

        # Merge renewal analysis
        renewal_df = pd.DataFrame(self.renewal_results)
        if not renewal_df.empty and "policy_no" in renewal_df.columns:
            renewal_df["policy_no"] = renewal_df["policy_no"].astype(str).str.strip()
            base = base.merge(
                renewal_df[[
                    "policy_no", "risk_score", "risk_category",
                    "recommended_premium", "under_quote_risk",
                    "over_quote_risk", "ai_remark",
                ]],
                on="policy_no", how="left",
            )

        # Merge claims analysis
        claims_df = pd.DataFrame(self.claims_results)
        if not claims_df.empty and "policy_no" in claims_df.columns:
            claims_df["policy_no"] = claims_df["policy_no"].astype(str).str.strip()
            base = base.merge(
                claims_df[[
                    "policy_no", "anomaly_flag", "anomaly_reasons",
                    "high_risk_flag", "trend_insight",
                    "preventive_recommendation",
                    "predicted_cost_without_preventive",
                    "predicted_cost_with_preventive",
                    "estimated_savings",
                ]],
                on="policy_no", how="left",
            )

        # Append enrollment-derived demographics
        demo_df = self._build_demographics()
        if not demo_df.empty:
            base = base.merge(demo_df, on="policy_no", how="left")

        # Derived financial columns
        base["premium_delta"] = (
            base.get("recommended_premium", base["renewal_premium"])
            - base["renewal_premium"].fillna(0)
        )
        base["premium_delta_pct"] = np.where(
            base["renewal_premium"].fillna(0) > 0,
            base["premium_delta"] / base["renewal_premium"],
            np.nan,
        )
        base["savings_pct"] = np.where(
            base.get("predicted_cost_without_preventive", pd.Series(np.nan)).fillna(0) > 0,
            base.get("estimated_savings", pd.Series(0)).fillna(0)
            / base.get("predicted_cost_without_preventive", pd.Series(1)),
            np.nan,
        )

        # Synthetic 3-year trend indicators (based on available data patterns)
        base = self._add_trend_indicators(base)

        # Clean and round
        base = self._finalise(base)

        logger.info(f"Dashboard dataset built: {len(base)} rows, {len(base.columns)} columns.")
        return base

    def export_to_excel(self, df: pd.DataFrame, output_path: str) -> None:
        """Save dashboard dataset to Excel."""
        from openpyxl import load_workbook
        from openpyxl.styles import Font, PatternFill, Alignment
        from openpyxl.utils import get_column_letter

        df.to_excel(output_path, index=False, engine="openpyxl")

        wb = load_workbook(output_path)
        ws = wb.active

        hdr_fill = PatternFill("solid", fgColor="1A3C6B")
        hdr_font = Font(bold=True, color="FFFFFF", name="Arial", size=10)
        center   = Alignment(horizontal="center", vertical="center", wrap_text=True)

        for cell in ws[1]:
            cell.fill = hdr_fill
            cell.font = hdr_font
            cell.alignment = center

        # Alternating row shading
        for row_idx, row in enumerate(ws.iter_rows(min_row=2, max_row=ws.max_row), start=1):
            fill_color = "EBF5FB" if row_idx % 2 == 0 else "FFFFFF"
            for cell in row:
                cell.fill = PatternFill("solid", fgColor=fill_color)

        for col_idx, col in enumerate(df.columns, start=1):
            max_len = max(len(str(col)), df[col].astype(str).str.len().max() or 0)
            ws.column_dimensions[get_column_letter(col_idx)].width = min(max_len + 2, 55)

        ws.freeze_panes = "A2"
        wb.save(output_path)
        logger.info(f"Dashboard dataset saved to {output_path}")

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _build_demographics(self) -> pd.DataFrame:
        """Aggregate enrollment data to get per-policy demographic metrics."""
        frames = []
        for bucket in ("preventive", "referral", "stp"):
            enroll = self.rag.get(bucket, {}).get("enrollments", pd.DataFrame())
            if enroll.empty or "policy_no" not in enroll.columns:
                continue
            frames.append(enroll)

        if not frames:
            return pd.DataFrame()

        all_enroll = pd.concat(frames, ignore_index=True)
        all_enroll["policy_no"] = all_enroll["policy_no"].astype(str).str.strip()

        rows = []
        for policy_no, grp in all_enroll.groupby("policy_no"):
            rec = {"policy_no": policy_no}

            if "age" in grp.columns:
                rec["avg_age"] = grp["age"].mean()
                rec["pct_age_50_plus"] = (grp["age"] >= 50).mean() * 100

            if "gender" in grp.columns:
                g = grp["gender"].str.upper().value_counts(normalize=True) * 100
                rec["pct_male"]   = g.get("M", g.get("MALE", 0))
                rec["pct_female"] = g.get("F", g.get("FEMALE", 0))

            if "relation" in grp.columns:
                rel_upper = grp["relation"].str.upper()
                employees  = rel_upper.isin(["SELF", "EMPLOYEE"]).sum()
                dependents = (~rel_upper.isin(["SELF", "EMPLOYEE"])).sum()
                spouse_ct  = rel_upper.isin(["SPOUSE", "WIFE", "HUSBAND"]).sum()
                rec["emp_dep_ratio"]    = employees / max(dependents, 1)
                rec["married_ratio"]    = spouse_ct / max(employees, 1)
                rec["total_members"]    = len(grp)

            rows.append(rec)

        return pd.DataFrame(rows).round(2)

    def _add_trend_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Add synthetic 3-year trend indicators.
        In production these would come from 3-year historical enrollment snapshots.
        Here we derive proxy indicators from current data patterns.
        """
        # Age increase trend proxy: if avg_age > 40 assume +1.5 y/y trend
        if "avg_age" in df.columns:
            df["avg_age_increase_trend_yoy"] = df["avg_age"].apply(
                lambda a: round(a * 0.03, 2) if pd.notna(a) else np.nan
            )
        else:
            df["avg_age_increase_trend_yoy"] = np.nan

        # Emp-dep ratio trend: slight rise (more families added each year)
        if "emp_dep_ratio" in df.columns:
            df["emp_dep_ratio_trend_yoy"] = df["emp_dep_ratio"].apply(
                lambda r: round(r * 0.05, 3) if pd.notna(r) else np.nan
            )
        else:
            df["emp_dep_ratio_trend_yoy"] = np.nan

        # Married ratio trend
        if "married_ratio" in df.columns:
            df["married_ratio_trend_yoy"] = df["married_ratio"].apply(
                lambda r: round(r * 0.02, 3) if pd.notna(r) else np.nan
            )
        else:
            df["married_ratio_trend_yoy"] = np.nan

        return df

    def _finalise(self, df: pd.DataFrame) -> pd.DataFrame:
        """Round financials and ensure clean column names."""
        float_cols = [
            "loss_ratio", "lr_with_ibnr", "risk_score", "recommended_premium",
            "premium_delta", "premium_delta_pct", "savings_pct",
            "predicted_cost_without_preventive", "predicted_cost_with_preventive",
            "estimated_savings", "avg_age", "emp_dep_ratio", "married_ratio",
        ]
        for col in float_cols:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce").round(2)

        # Convert list columns to string for Excel/JSON serialisation
        for col in ["anomaly_reasons"]:
            if col in df.columns:
                df[col] = df[col].apply(
                    lambda x: "; ".join(x) if isinstance(x, list) else str(x or "")
                )

        return df.reset_index(drop=True)
