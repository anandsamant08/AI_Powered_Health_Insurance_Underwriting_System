"""
rag_processor.py
================
Builds a structured Retrieval-Augmented Generation (RAG) knowledge context
from the supplementary enrollment and claim datasets.

The RAG context is passed verbatim to the LLM so it can reason about:
  - Preventive healthcare patterns
  - Referral case profiles
  - STP eligibility benchmarks
  - Demographic risk signals (age, gender, dependency ratio, marital ratio)
"""

import logging
from typing import Dict, List

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

# Chronic / lifestyle condition keywords used for preventive tagging
CHRONIC_KEYWORDS = [
    "diabetes", "hypertension", "cardiac", "heart", "renal", "kidney",
    "liver", "cancer", "obesity", "thyroid", "respiratory", "copd",
    "asthma", "stroke", "ortho", "joint", "spine", "mental", "psych",
]


class RAGProcessor:
    """
    Builds a textual RAG knowledge context summarising each policy's
    claim profile, demographics, and preventive triggers.
    """

    def __init__(self, rag_datasets: Dict[str, Dict]):
        """
        Parameters
        ----------
        rag_datasets : dict
            Output of DataLoader.load_rag_datasets():
            {bucket: {'claims': df, 'enrollments': df}}
        """
        self.rag = rag_datasets

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def build_policy_context(self, policy_no: str, bucket: str) -> str:
        """
        Return a compact textual summary for a single policy to feed
        into the LLM prompt as RAG context.
        """
        claims_df = self.rag.get(bucket, {}).get("claims", pd.DataFrame())
        enroll_df = self.rag.get(bucket, {}).get("enrollments", pd.DataFrame())

        # Filter to this policy (normalise both sides to string)
        policy_claims = claims_df[
            claims_df["policy_no"].astype(str).str.strip() == str(policy_no).strip()
        ] if not claims_df.empty else pd.DataFrame()

        policy_enroll = enroll_df[
            enroll_df["policy_no"].astype(str).str.strip() == str(policy_no).strip()
        ] if not enroll_df.empty else pd.DataFrame()

        sections = []
        sections.append(self._enrollment_summary(policy_enroll, policy_no))
        sections.append(self._claim_summary(policy_claims, policy_no))
        sections.append(self._demographic_signals(policy_enroll))
        sections.append(self._chronic_disease_profile(policy_claims))
        sections.append(self._top_diagnoses(policy_claims))

        return "\n\n".join(s for s in sections if s)

    def build_global_context(self) -> str:
        """
        Return a global summary of all RAG data (used for portfolio-level
        LLM prompts).
        """
        parts = []
        for bucket in ("preventive", "referral", "stp"):
            claims = self.rag.get(bucket, {}).get("claims", pd.DataFrame())
            enroll = self.rag.get(bucket, {}).get("enrollments", pd.DataFrame())
            if claims.empty and enroll.empty:
                continue
            parts.append(f"=== {bucket.upper()} BUCKET OVERVIEW ===")
            if not enroll.empty and "age" in enroll.columns:
                avg_age = enroll["age"].mean()
                parts.append(f"Average member age: {avg_age:.1f} years")
            if not claims.empty and "CLAIMED_AMT" in claims.columns:
                total_claimed = claims["CLAIMED_AMT"].sum()
                avg_claimed = claims["CLAIMED_AMT"].mean()
                parts.append(
                    f"Total claimed: ₹{total_claimed:,.0f}  |  "
                    f"Avg per claim: ₹{avg_claimed:,.0f}  |  "
                    f"Claim count: {len(claims)}"
                )
                if "CHAPTER_DESCR" in claims.columns:
                    top = (
                        claims.groupby("CHAPTER_DESCR")["CLAIMED_AMT"]
                        .sum()
                        .nlargest(3)
                    )
                    parts.append("Top diagnosis chapters by cost: " +
                                 ", ".join(f"{k} (₹{v:,.0f})" for k, v in top.items()))
        return "\n".join(parts) if parts else "No RAG context available."

    # ------------------------------------------------------------------
    # Private section builders
    # ------------------------------------------------------------------

    def _enrollment_summary(self, df: pd.DataFrame, policy_no: str) -> str:
        if df.empty:
            return f"Enrollment data: Not available for policy {policy_no}."
        lines = [f"ENROLLMENT SUMMARY (Policy {policy_no}):"]
        lines.append(f"  Total members enrolled: {len(df)}")
        if "age" in df.columns:
            lines.append(f"  Avg age: {df['age'].mean():.1f}  |  "
                         f"Min: {df['age'].min():.0f}  |  Max: {df['age'].max():.0f}")
            age_dist = df["age"].apply(_age_band).value_counts().to_dict()
            lines.append(f"  Age distribution: {age_dist}")
        if "gender" in df.columns:
            g = df["gender"].str.upper().value_counts(normalize=True) * 100
            lines.append(f"  Gender mix: " +
                         ", ".join(f"{k}: {v:.0f}%" for k, v in g.items()))
        if "relation" in df.columns:
            rel = df["relation"].str.upper().value_counts().to_dict()
            employees = rel.get("SELF", 0) + rel.get("EMPLOYEE", 0)
            dependents = sum(v for k, v in rel.items()
                             if k not in ("SELF", "EMPLOYEE"))
            lines.append(
                f"  Employee-to-Dependent ratio: "
                f"{employees}E / {dependents}D = "
                f"{(employees / max(dependents, 1)):.2f}"
            )
            married_proxy = rel.get("SPOUSE", 0) + rel.get("WIFE", 0) + rel.get("HUSBAND", 0)
            lines.append(f"  Spouse/partner count (married proxy): {married_proxy}")
        if "sum_insured" in df.columns:
            lines.append(
                f"  Sum insured — Avg: ₹{df['sum_insured'].mean():,.0f}  |  "
                f"Max: ₹{df['sum_insured'].max():,.0f}"
            )
        return "\n".join(lines)

    def _claim_summary(self, df: pd.DataFrame, policy_no: str) -> str:
        if df.empty:
            return f"Claim data: Not available for policy {policy_no}."
        lines = [f"CLAIM SUMMARY (Policy {policy_no}):"]
        lines.append(f"  Total claims: {len(df)}")
        if "CLAIMED_AMT" in df.columns:
            lines.append(
                f"  Total claimed: ₹{df['CLAIMED_AMT'].sum():,.0f}  |  "
                f"Avg: ₹{df['CLAIMED_AMT'].mean():,.0f}  |  "
                f"Max: ₹{df['CLAIMED_AMT'].max():,.0f}"
            )
        if "ZZG-PAID_AMT" in df.columns:
            lines.append(f"  Total paid: ₹{df['ZZG-PAID_AMT'].sum():,.0f}")
        if "TREATMENT_TYPE" in df.columns:
            tt = df["TREATMENT_TYPE"].value_counts().head(3).to_dict()
            lines.append(f"  Treatment types: {tt}")
        if "HOSPITALIZATION_DAYS" in df.columns:
            lines.append(
                f"  Avg hospitalisation days: {df['HOSPITALIZATION_DAYS'].mean():.1f}"
            )
        return "\n".join(lines)

    def _demographic_signals(self, df: pd.DataFrame) -> str:
        if df.empty or "age" not in df.columns:
            return ""
        signals = ["DEMOGRAPHIC RISK SIGNALS:"]
        avg_age = df["age"].mean()
        high_age_pct = (df["age"] >= 50).mean() * 100
        signals.append(
            f"  Members aged 50+: {high_age_pct:.1f}%  "
            f"(avg age {avg_age:.1f} — "
            f"{'HIGH RISK' if avg_age >= 45 else 'MODERATE' if avg_age >= 35 else 'LOW'} utilisation bracket)"
        )
        return "\n".join(signals)

    def _chronic_disease_profile(self, df: pd.DataFrame) -> str:
        if df.empty:
            return ""
        text_cols = [c for c in ("FINAL_DIAGNOSIS", "CODE_DESCR", "CHAPTER_DESCR",
                                  "COMORBIDITY_LIST") if c in df.columns]
        if not text_cols:
            return ""
        combined = df[text_cols].fillna("").astype(str).agg(" ".join, axis=1).str.lower()
        found = [kw for kw in CHRONIC_KEYWORDS if combined.str.contains(kw).any()]
        if not found:
            return ""
        return (
            "CHRONIC / LIFESTYLE DISEASE INDICATORS:\n"
            f"  Detected: {', '.join(found)}\n"
            f"  Preventive care recommendation triggered: YES"
        )

    def _top_diagnoses(self, df: pd.DataFrame, n: int = 5) -> str:
        if df.empty or "CHAPTER_DESCR" not in df.columns:
            return ""
        top = (
            df.groupby("CHAPTER_DESCR")
            .agg(claim_count=("CLAIMED_AMT", "count"),
                 total_cost=("CLAIMED_AMT", "sum"))
            .sort_values("total_cost", ascending=False)
            .head(n)
        )
        lines = ["TOP DIAGNOSIS CHAPTERS (by cost):"]
        for chapter, row in top.iterrows():
            lines.append(
                f"  {chapter}: {row['claim_count']} claims, "
                f"₹{row['total_cost']:,.0f} total cost"
            )
        return "\n".join(lines)


# ------------------------------------------------------------------
# Utility
# ------------------------------------------------------------------

def _age_band(age: float) -> str:
    if pd.isna(age):
        return "Unknown"
    if age < 18:
        return "<18"
    if age < 30:
        return "18-29"
    if age < 40:
        return "30-39"
    if age < 50:
        return "40-49"
    if age < 60:
        return "50-59"
    return "60+"
