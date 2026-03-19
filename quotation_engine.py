"""
quotation_engine.py
===================
Generates the Updated Quotation Dataset (Output 2).

Takes the primary LR DataFrame + LLM/rule-based analysis results and
produces a clean, enriched dataset ready for underwriter review and
dashboard rendering.

Output columns added to the original dataset:
  - Recommended_Renewal_Premium
  - Risk_Score
  - Risk_Category
  - AI_Remark
  - Under_Quote_Risk
  - Over_Quote_Risk
  - Premium_Delta (recommended vs existing)
  - Premium_Delta_Pct
"""

import logging
from typing import Any, Dict, List

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


class QuotationEngine:
    """
    Enriches the primary LR DataFrame with underwriting recommendations.

    Usage
    -----
    engine = QuotationEngine(lr_df, analysis_results)
    quotation_df = engine.build()
    """

    def __init__(self, lr_df: pd.DataFrame, analysis_results: List[Dict[str, Any]]):
        """
        Parameters
        ----------
        lr_df : pd.DataFrame
            Primary dataset loaded by DataLoader.load_primary()
        analysis_results : list of dict
            One dict per policy row, output from LLMAnalyzer.analyze_renewal_risk()
        """
        self.lr_df = lr_df.copy()
        self.results = analysis_results

    def build(self) -> pd.DataFrame:
        """
        Merge analysis results into the LR DataFrame and return the
        enriched quotation dataset.
        """
        logger.info("Building updated quotation dataset…")

        results_df = pd.DataFrame(self.results)

        # Ensure policy_no is string in both
        self.lr_df["policy_no"] = self.lr_df["policy_no"].astype(str).str.strip()
        if "policy_no" in results_df.columns:
            results_df["policy_no"] = results_df["policy_no"].astype(str).str.strip()

        # Merge on policy_no
        enriched = self.lr_df.merge(
            results_df[[
                "policy_no", "risk_score", "risk_category",
                "recommended_premium", "under_quote_risk",
                "over_quote_risk", "ai_remark",
            ]],
            on="policy_no",
            how="left",
        )

        # Compute delta columns (use renewal_premium as baseline)
        enriched["premium_delta"] = (
            enriched["recommended_premium"].fillna(enriched["renewal_premium"])
            - enriched["renewal_premium"].fillna(0)
        )
        enriched["premium_delta_pct"] = np.where(
            enriched["renewal_premium"].fillna(0) > 0,
            enriched["premium_delta"] / enriched["renewal_premium"],
            np.nan,
        )

        # Rename for presentation
        rename_map = {
            "risk_score":            "Risk_Score",
            "risk_category":         "Risk_Category",
            "recommended_premium":   "Recommended_Renewal_Premium",
            "under_quote_risk":      "Under_Quote_Risk",
            "over_quote_risk":       "Over_Quote_Risk",
            "ai_remark":             "AI_Remark",
            "premium_delta":         "Premium_Delta",
            "premium_delta_pct":     "Premium_Delta_Pct",
        }
        enriched = enriched.rename(columns=rename_map)

        # Round financials
        for col in ["Recommended_Renewal_Premium", "Premium_Delta"]:
            if col in enriched.columns:
                enriched[col] = enriched[col].round(2)
        if "Premium_Delta_Pct" in enriched.columns:
            enriched["Premium_Delta_Pct"] = enriched["Premium_Delta_Pct"].round(4)
        if "Risk_Score" in enriched.columns:
            enriched["Risk_Score"] = enriched["Risk_Score"].round(1)

        logger.info(f"Quotation dataset built: {len(enriched)} policies, "
                    f"{len(enriched.columns)} columns.")
        return enriched

    def export_to_excel(self, df: pd.DataFrame, output_path: str) -> None:
        """Save the quotation dataset to Excel with basic formatting."""
        from openpyxl import load_workbook
        from openpyxl.styles import Font, PatternFill, Alignment, numbers
        from openpyxl.utils import get_column_letter

        df.to_excel(output_path, index=False, engine="openpyxl")

        wb = load_workbook(output_path)
        ws = wb.active

        # Header styling
        header_fill = PatternFill("solid", fgColor="1F4E79")
        header_font = Font(bold=True, color="FFFFFF", name="Arial", size=10)
        center = Alignment(horizontal="center", vertical="center", wrap_text=True)

        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = center

        # Risk category colour rows
        risk_colors = {
            "Very High": "FFB3B3",
            "High":      "FFD9B3",
            "Medium-High": "FFFACD",
            "Medium":    "FFFFCC",
            "Low-Medium": "E2F0D9",
            "Low":       "C6EFCE",
        }
        try:
            risk_col_idx = df.columns.get_loc("Risk_Category") + 1
        except KeyError:
            risk_col_idx = None

        if risk_col_idx:
            for row_idx, row in enumerate(ws.iter_rows(min_row=2, max_row=ws.max_row), start=0):
                risk_val = df["Risk_Category"].iloc[row_idx] if row_idx < len(df) else ""
                color = risk_colors.get(str(risk_val), "FFFFFF")
                fill = PatternFill("solid", fgColor=color)
                for cell in row:
                    cell.fill = fill

        # Auto column width
        for col_idx, col in enumerate(df.columns, start=1):
            max_len = max(len(str(col)), df[col].astype(str).str.len().max() or 0)
            ws.column_dimensions[get_column_letter(col_idx)].width = min(max_len + 2, 50)

        ws.freeze_panes = "A2"
        wb.save(output_path)
        logger.info(f"Quotation dataset saved to {output_path}")
