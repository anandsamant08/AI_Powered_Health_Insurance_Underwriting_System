"""
data_loader.py
==============
Handles loading and pre-processing of all input Excel datasets.
Supports the primary LR dataset and all RAG knowledge-base datasets.
"""

import logging
import pandas as pd
import numpy as np
from pathlib import Path
from typing import Dict, Optional, Tuple

logger = logging.getLogger(__name__)


class DataLoader:
    """
    Loads and validates all input Excel datasets for the underwriting system.

    Datasets handled:
        - hakathon_LR.xlsx          : Primary group policy + LR dataset
        - Claims_dump_Preventive.xlsx  : Claim dumps for Preventive bucket
        - Enrollment_Preventive.xlsx   : Enrollments for Preventive bucket
        - Claim_dump_Referral.xlsx     : Claim dumps for Referral bucket
        - Enrollment_Referal.xlsx      : Enrollments for Referral bucket
        - Claim_dump_STP.xlsx          : Claim dumps for STP bucket
        - Enrollment_STP.xlsx          : Enrollments for STP bucket
    """

    # -----------------------------------------------------------------------
    # Column aliases – normalise the messy Excel header names once
    # -----------------------------------------------------------------------
    LR_COL_MAP = {
        "Sr No": "sr_no",
        "Policy No": "policy_no",
        "TXT_CUSTOMER_NAME": "customer_name",
        "Status": "status",
        "Policy Type": "policy_type",
        "Policy Start Date": "policy_start_date",
        "Policy End Date": "policy_end_date",
        "GWP - Start": "gwp_start",
        "GWP Expiry": "gwp_expiry",
        "Lives-Start": "lives_start",
        "Lives End": "lives_end",
        "renewal lives": "renewal_lives",
        "Avg Lives": "avg_lives",
        "Incurred Claims": "incurred_claims",
        "LR": "loss_ratio",
        "LR With IBNR": "lr_with_ibnr",
        "Annualization days": "annualization_days",
        "claim Status": "claim_status",
        "annualized - IC": "annualized_ic",
        "renewal - IC": "renewal_ic",
        "expiry Burn Cost - per life": "expiry_burn_cost_per_life",
        "renewal Burn Cost - per life": "renewal_burn_cost_per_life",
        "Renewal - gross per life": "renewal_gross_per_life",
        "renewal premium": "renewal_premium",
        "per life-expiry": "per_life_expiry",
        "per life - renewal": "per_life_renewal",
        "Claim Count": "claim_count",
        "Branch Location": "branch_location",
        "IMD Name": "imd_name",
        "IMD Code": "imd_code",
        "Channel code": "channel_code",
        "Sub-Vertical": "sub_vertical",
        "Vertical Type": "vertical_type",
        "Status.1": "status_1",
        "COA - expiring": "coa_expiring",
        "COA - renewal": "coa_renewal",
        "COR": "cor",
    }

    ENROLL_COL_MAP = {
        "Sl. No": "sl_no",
        "Emp ID": "emp_id",
        "Name": "name",
        "Date of Birth": "dob",
        "Age": "age",
        "Age-Band": "age_band",
        "Gender": "gender",
        "Relation": "relation",
        "Sum Insured": "sum_insured",
    }

    CLAIM_KEY_COLS = [
        "MEMBER_ID", "EMPNO", "EMPLOYEE", "POLICY_NUMBER", "CUSTOMER_NAME",
        "POLICY_FROM_DATE", "POLICY_TO_DATE", "AGE", "GENDER",
        "INITIAL_DIAGNOSIS", "FINAL_DIAGNOSIS", "ICD_CODE", "CODE_DESCR",
        "ICD_CHAPTER_CODE", "CHAPTER_DESCR", "TREATMENT_TYPE",
        "CLAIMED_AMT", "ZZG-PAID_AMT", "ZZF-OUTSTANDING_AMT",
        "HOSPITALIZATION_DAYS", "ADMISSION_DT", "DISCHARGE_DT",
        "O-MEMBER_RELATIONSHIP", "COMORBIDITY_FLAG", "COMORBIDITY_LIST",
        "SUM_INSURED_AMT", "POLICY_TYPE", "PRODUCT_CODE", "Age",
    ]

    def __init__(self, data_dir: str):
        self.data_dir = Path(data_dir)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def load_primary(self) -> pd.DataFrame:
        """Load and clean the main LR dataset (hakathon_LR.xlsx)."""
        path = self.data_dir / "hakathon_LR.xlsx"
        logger.info(f"Loading primary LR dataset from {path}")
        try:
            df = pd.read_excel(path, sheet_name="Original", engine="openpyxl")
            df = df.rename(columns=self.LR_COL_MAP)
            df = self._clean_lr(df)
            logger.info(f"Primary dataset loaded: {len(df)} policies")
            return df
        except Exception as e:
            logger.error(f"Failed to load primary dataset: {e}")
            raise

    def load_rag_datasets(self) -> Dict[str, Dict]:
        """
        Load all RAG knowledge-base datasets.
        Returns a dict keyed by bucket ('preventive', 'referral', 'stp').
        Each value has 'claims' and 'enrollments' DataFrames.
        """
        rag = {}
        configs = [
            ("preventive",  "Claims_dump_Preventive.xlsx", "Enrollment_Preventive.xlsx"),
            ("referral",    "Claim_dump_Referral.xlsx",    "Enrollment_Referal.xlsx"),
            ("stp",         "Claim_dump_STP.xlsx",         "Enrollment_STP.xlsx"),
        ]
        for bucket, claim_file, enroll_file in configs:
            logger.info(f"Loading RAG datasets for bucket: {bucket}")
            rag[bucket] = {
                "claims":      self._load_multisheet_claims(claim_file, bucket),
                "enrollments": self._load_multisheet_enrollments(enroll_file, bucket),
            }
        return rag

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _load_multisheet_claims(self, filename: str, bucket: str) -> pd.DataFrame:
        path = self.data_dir / filename
        try:
            xls = pd.ExcelFile(path, engine="openpyxl")
            frames = []
            for sheet in xls.sheet_names:
                df = pd.read_excel(xls, sheet_name=sheet)
                available = [c for c in self.CLAIM_KEY_COLS if c in df.columns]
                df = df[available].copy()
                df["policy_no"] = sheet
                df["bucket"] = bucket
                frames.append(df)
            combined = pd.concat(frames, ignore_index=True)
            combined = self._clean_claims(combined)
            logger.info(f"  {filename}: {len(combined)} claim rows across {len(xls.sheet_names)} policies")
            return combined
        except Exception as e:
            logger.error(f"Failed to load {filename}: {e}")
            return pd.DataFrame()

    def _load_multisheet_enrollments(self, filename: str, bucket: str) -> pd.DataFrame:
        path = self.data_dir / filename
        try:
            xls = pd.ExcelFile(path, engine="openpyxl")
            frames = []
            for sheet in xls.sheet_names:
                df = pd.read_excel(xls, sheet_name=sheet)
                df = df.rename(columns=self.ENROLL_COL_MAP)
                # extract policy_no from sheet name (first token before '-')
                df["policy_no"] = sheet.split("-")[0].strip()
                df["bucket"] = bucket
                frames.append(df)
            combined = pd.concat(frames, ignore_index=True)
            combined = self._clean_enrollments(combined)
            logger.info(f"  {filename}: {len(combined)} enrolled members across {len(xls.sheet_names)} policies")
            return combined
        except Exception as e:
            logger.error(f"Failed to load {filename}: {e}")
            return pd.DataFrame()

    # ------------------------------------------------------------------
    # Cleaning methods
    # ------------------------------------------------------------------

    def _clean_lr(self, df: pd.DataFrame) -> pd.DataFrame:
        numeric_cols = [
            "gwp_start", "gwp_expiry", "lives_start", "lives_end",
            "renewal_lives", "avg_lives", "incurred_claims", "loss_ratio",
            "lr_with_ibnr", "annualization_days", "annualized_ic",
            "renewal_ic", "expiry_burn_cost_per_life", "renewal_burn_cost_per_life",
            "renewal_gross_per_life", "renewal_premium", "per_life_expiry",
            "per_life_renewal", "claim_count", "coa_expiring", "coa_renewal", "cor",
        ]
        for col in numeric_cols:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce")

        # Derive loss ratio if column missing / zero
        mask = df["loss_ratio"].isna() | (df["loss_ratio"] == 0)
        safe_gwp = df["gwp_start"].replace(0, np.nan)
        df.loc[mask, "loss_ratio"] = df.loc[mask, "incurred_claims"] / safe_gwp.loc[mask]

        # Rule engine bucket assignment
        df["rule_bucket"] = df["loss_ratio"].apply(self._assign_bucket)

        df = df.dropna(subset=["policy_no"])
        df["policy_no"] = df["policy_no"].astype(str).str.strip()
        logger.debug(f"LR clean complete. Buckets: {df['rule_bucket'].value_counts().to_dict()}")
        return df.reset_index(drop=True)

    @staticmethod
    def _assign_bucket(lr: float) -> str:
        """Apply underwriting rule engine: LR → bucket."""
        if pd.isna(lr):
            return "unknown"
        if lr > 1.0:
            return "preventive"
        if lr >= 0.5:
            return "referral"
        return "stp"

    @staticmethod
    def _clean_claims(df: pd.DataFrame) -> pd.DataFrame:
        for col in ["CLAIMED_AMT", "ZZG-PAID_AMT", "ZZF-OUTSTANDING_AMT",
                    "HOSPITALIZATION_DAYS", "SUM_INSURED_AMT", "AGE", "Age"]:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce")
        for col in ["ADMISSION_DT", "DISCHARGE_DT", "POLICY_FROM_DATE", "POLICY_TO_DATE"]:
            if col in df.columns:
                df[col] = pd.to_datetime(df[col], errors="coerce")
        return df

    @staticmethod
    def _clean_enrollments(df: pd.DataFrame) -> pd.DataFrame:
        if "age" in df.columns:
            df["age"] = pd.to_numeric(df["age"], errors="coerce")
        if "sum_insured" in df.columns:
            df["sum_insured"] = pd.to_numeric(df["sum_insured"], errors="coerce")
        if "dob" in df.columns:
            df["dob"] = pd.to_datetime(df["dob"], errors="coerce")
        return df
