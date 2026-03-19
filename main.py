"""
main.py
=======
Zurich Kotak General Insurance — AI-Powered Underwriting Analytics System
=========================================================================

Orchestrates the full pipeline:
  1. File watcher monitors data directory
  2. DataLoader ingests LR + RAG datasets
  3. RAGProcessor builds per-policy knowledge context
  4. LLMAnalyzer generates risk scores, premium recommendations, anomaly flags
  5. QuotationEngine produces Output 2 (updated quotation dataset)
  6. DashboardDataBuilder produces Output 1 (dashboard analytics dataset)

Dashboard v2.0 Enhancements (streamlit_dashboard_enhanced.py):
  - Portfolio Tab   : Portfolio summary + Individual Client view with Burn Cost vs Preventive Cost
  - Premium Tab     : AI explanations on hover + expandable per-client rationale (10-15 lines each)
  - Anomalies Tab   : Sortable table + Intervention Model + Lives Affected + Cost + Expected Savings
  - Preventive ROI  : Clearly labelled Claim Costs vs Client ROI on Premium
  - Quotation Table : Filter/sort controls on headers + AI Quotation Explanation column per client
  - AI Summary Tab  : Structured sections with Sales Pitch Points + Cost Savings Achieved + headings

Run modes:
  python main.py                    → starts file watcher (production)
  python main.py --run-now          → immediate single run (CI/testing)
  python main.py --run-now --no-llm → run without LLM (rule-based fallback)
"""

import argparse
import logging
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import pandas as pd

# ── Module imports ──────────────────────────────────────────────────────────
from data_loader import DataLoader
from rag_processor import RAGProcessor
from llm_analyzer import LLMAnalyzer
from quotation_engine import QuotationEngine
from dashboard_data import DashboardDataBuilder
from file_watcher import FileWatcher

# ── Logging setup ───────────────────────────────────────────────────────────
LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
logging.basicConfig(
    level=logging.INFO,
    format=LOG_FORMAT,
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("underwriting_system.log", mode="a"),
    ],
)
logger = logging.getLogger("main")

# ── Configuration ────────────────────────────────────────────────────────────
DATA_DIR   = os.getenv("UW_DATA_DIR",   str(Path(__file__).parent.parent / "data"))
OUTPUT_DIR = os.getenv("UW_OUTPUT_DIR", str(Path(__file__).parent.parent / "outputs"))
TRIGGER_FILE = "hakathon_LR.xlsx"
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")


# ════════════════════════════════════════════════════════════════════════════
# Core Pipeline
# ════════════════════════════════════════════════════════════════════════════

def run_pipeline(filepath: str = None, use_llm: bool = True) -> None:
    """
    Execute the complete underwriting analytics pipeline.

    Parameters
    ----------
    filepath  : path to the triggered file (informational only)
    use_llm   : if False, skip LLM and use rule-based fallback exclusively
    """
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    logger.info(f"{'='*70}")
    logger.info(f"Pipeline run started  →  run_id={run_id}")
    logger.info(f"Triggered by: {filepath or 'manual'}")
    logger.info(f"{'='*70}")

    # ── Step 1: Data Loading ─────────────────────────────────────────────────
    logger.info("STEP 1 — Loading datasets…")
    loader = DataLoader(DATA_DIR)
    lr_df  = loader.load_primary()
    rag    = loader.load_rag_datasets()
    logger.info(f"Primary LR dataset: {len(lr_df)} policies loaded.")

    # Bucket distribution
    bucket_dist = lr_df["rule_bucket"].value_counts().to_dict()
    logger.info(f"Rule bucket distribution: {bucket_dist}")

    # ── Step 2: RAG Processing ───────────────────────────────────────────────
    logger.info("STEP 2 — Building RAG context…")
    rag_processor = RAGProcessor(rag)
    global_rag_context = rag_processor.build_global_context()
    logger.info("Global RAG context built.")

    # ── Step 3: LLM Analysis ─────────────────────────────────────────────────
    logger.info("STEP 3 — Running LLM analysis…")
    api_key = OPENAI_API_KEY if use_llm else ""
    analyzer = LLMAnalyzer(api_key=api_key)

    renewal_results = []
    claims_results  = []

    total = len(lr_df)
    for idx, row in lr_df.iterrows():
        policy_no = str(row.get("policy_no", ""))
        bucket    = str(row.get("rule_bucket", "stp"))

        # Per-policy RAG context
        policy_rag = rag_processor.build_policy_context(policy_no, bucket)
        combined_rag = f"{policy_rag}\n\n{global_rag_context}"

        row_dict = row.to_dict()
        row_dict["policy_no"] = policy_no

        # Renewal risk assessment
        renewal = analyzer.analyze_renewal_risk(row_dict, combined_rag)
        renewal["policy_no"] = policy_no
        renewal_results.append(renewal)

        # Claim trend analysis
        claims = analyzer.analyze_claim_trends(row_dict, combined_rag)
        claims["policy_no"] = policy_no
        claims_results.append(claims)

        if (idx + 1) % 10 == 0 or (idx + 1) == total:
            logger.info(f"  Processed {idx + 1}/{total} policies…")

    logger.info(f"LLM analysis complete: {len(renewal_results)} renewal + "
                f"{len(claims_results)} claims analyses.")

    # ── Step 4: Generate Outputs ─────────────────────────────────────────────
    logger.info("STEP 4 — Generating output datasets…")
    Path(OUTPUT_DIR).mkdir(parents=True, exist_ok=True)

    # Output 2 — Updated Quotation Dataset
    logger.info("Building Output 2: Updated Quotation Dataset…")
    q_engine = QuotationEngine(lr_df, renewal_results)
    quotation_df = q_engine.build()
    q_path = str(Path(OUTPUT_DIR) / f"quotation_dataset_{run_id}.xlsx")
    q_engine.export_to_excel(quotation_df, q_path)
    logger.info(f"Output 2 saved → {q_path}")

    # Output 1 — Dashboard Analytics Dataset
    logger.info("Building Output 1: Dashboard Analytics Dataset…")
    dash_builder = DashboardDataBuilder(lr_df, renewal_results, claims_results, rag)
    dashboard_df = dash_builder.build()
    d_path = str(Path(OUTPUT_DIR) / f"dashboard_dataset_{run_id}.xlsx")
    dash_builder.export_to_excel(dashboard_df, d_path)
    logger.info(f"Output 1 saved → {d_path}")

    # Also save CSVs for Streamlit consumption
    quotation_df.to_csv(str(Path(OUTPUT_DIR) / "latest_quotation.csv"), index=False)
    dashboard_df.to_csv(str(Path(OUTPUT_DIR) / "latest_dashboard.csv"), index=False)

    # ── Step 5: Summary Report ───────────────────────────────────────────────
    _print_summary(lr_df, quotation_df, dashboard_df, run_id)

    logger.info(f"{'='*70}")
    logger.info(f"Pipeline run COMPLETE  →  run_id={run_id}")
    logger.info(f"{'='*70}")

    return quotation_df, dashboard_df


def _print_summary(lr_df, quotation_df, dashboard_df, run_id):
    """Print a concise pipeline summary to stdout."""
    print(f"\n{'━'*70}")
    print(f"  ZURICH KOTAK — UNDERWRITING ANALYTICS  |  Run: {run_id}")
    print(f"{'━'*70}")
    print(f"  Total policies analysed : {len(lr_df)}")

    bucket_dist = lr_df["rule_bucket"].value_counts()
    for b, c in bucket_dist.items():
        print(f"  {b.upper():>15} bucket : {c} policies")

    if "Risk_Category" in quotation_df.columns:
        risk_dist = quotation_df["Risk_Category"].value_counts()
        print(f"\n  Risk distribution:")
        for cat, cnt in risk_dist.items():
            print(f"    {cat:<15}: {cnt}")

    if "Recommended_Renewal_Premium" in quotation_df.columns:
        total_rec = quotation_df["Recommended_Renewal_Premium"].sum()
        total_existing = quotation_df["renewal_premium"].fillna(0).sum()
        delta = total_rec - total_existing
        print(f"\n  Existing Renewal Premium Total  : ₹{total_existing:>15,.0f}")
        print(f"  Recommended Premium Total       : ₹{total_rec:>15,.0f}")
        print(f"  Net Adjustment                  : ₹{delta:>+15,.0f}")

    if "estimated_savings" in dashboard_df.columns:
        savings = dashboard_df["estimated_savings"].fillna(0).sum()
        print(f"\n  Est. Preventive Care Savings    : ₹{savings:>15,.0f}")

    if "anomaly_flag" in dashboard_df.columns:
        anomalies = dashboard_df["anomaly_flag"].sum()
        print(f"  Policies with Anomaly Flags     : {int(anomalies)}")

    print(f"{'━'*70}\n")


# ════════════════════════════════════════════════════════════════════════════
# Entry Point
# ════════════════════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(
        description="Zurich Kotak AI Underwriting Analytics System"
    )
    parser.add_argument(
        "--run-now", action="store_true",
        help="Run pipeline immediately without waiting for file event"
    )
    parser.add_argument(
        "--no-llm", action="store_true",
        help="Disable LLM and use rule-based fallback only"
    )
    parser.add_argument(
        "--data-dir", type=str, default=DATA_DIR,
        help=f"Directory containing input Excel files (default: {DATA_DIR})"
    )
    parser.add_argument(
        "--output-dir", type=str, default=OUTPUT_DIR,
        help=f"Output directory for generated files (default: {OUTPUT_DIR})"
    )
    args = parser.parse_args()

    # Override globals if CLI args provided
    if args.data_dir != DATA_DIR or args.output_dir != OUTPUT_DIR:
        import main as _m
        _m.DATA_DIR   = args.data_dir
        _m.OUTPUT_DIR = args.output_dir

    use_llm = not args.no_llm

    if args.run_now:
        logger.info("--run-now flag: executing pipeline immediately.")
        run_pipeline(
            filepath=str(Path(DATA_DIR) / TRIGGER_FILE),
            use_llm=use_llm,
        )
    else:
        logger.info("Starting file watcher…")
        watcher = FileWatcher(
            watch_dir=DATA_DIR,
            trigger_filename=TRIGGER_FILE,
            pipeline_callback=lambda path: run_pipeline(path, use_llm),
        )
        watcher.start()
        logger.info(
            f"Watching {DATA_DIR} for {TRIGGER_FILE}. "
            "Press Ctrl+C to stop."
        )
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            logger.info("Shutting down…")
            watcher.stop()


if __name__ == "__main__":
    main()
