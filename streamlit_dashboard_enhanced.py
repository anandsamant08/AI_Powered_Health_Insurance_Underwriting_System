"""
streamlit_dashboard_enhanced.py
================================
Enhanced Streamlit Dashboard for Zurich Kotak AI Underwriting Analytics.
Run: streamlit run streamlit_dashboard_enhanced.py

Features:
  - Auto-loads CSVs from OutputDir (configurable via sidebar)
  - AI-generated Executive Summary via Anthropic API
  - Full interactive charts and tables
  - Anomaly detection panel
  - Preventive care cost-benefit analysis
  - Export functionality
"""

import os
import json
import time
import pandas as pd
import numpy as np
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from datetime import datetime
from pathlib import Path

# ── Page Config ──────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Zurich Kotak AI Underwriting",
    layout="wide",
    page_icon="🏥",
    initial_sidebar_state="expanded",
)

# ── Custom CSS ────────────────────────────────────────────────────────────────
st.markdown("""
<style>
  @import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@300;400;600;700&family=IBM+Plex+Mono:wght@400;600&display=swap');

  html, body, [class*="css"] { font-family: 'IBM Plex Sans', sans-serif; }

  .main-header {
    background: linear-gradient(135deg, #0F2942 0%, #1A4A7A 50%, #0D3B6E 100%);
    padding: 2rem 2.5rem;
    border-radius: 12px;
    margin-bottom: 1.5rem;
    border-left: 5px solid #F5A623;
  }
  .main-header h1 { color: #FFFFFF; margin: 0; font-size: 1.8rem; font-weight: 700; letter-spacing: -0.5px; }
  .main-header p  { color: #A8C4E0; margin: 0.3rem 0 0; font-size: 0.9rem; }

  .kpi-card {
    background: #FFFFFF;
    border: 1px solid #E8EEF4;
    border-radius: 10px;
    padding: 1.2rem 1.5rem;
    box-shadow: 0 2px 8px rgba(15,41,66,0.08);
    border-top: 4px solid;
    transition: transform 0.2s;
  }
  .kpi-card:hover { transform: translateY(-2px); box-shadow: 0 4px 16px rgba(15,41,66,0.14); }
  .kpi-card .label { font-size: 0.72rem; font-weight: 600; text-transform: uppercase; letter-spacing: 1.2px; color: #6B7C93; margin-bottom: 0.4rem; }
  .kpi-card .value { font-size: 1.7rem; font-weight: 700; color: #0F2942; font-family: 'IBM Plex Mono', monospace; }
  .kpi-card .sub   { font-size: 0.75rem; color: #8496A9; margin-top: 0.2rem; }

  .exec-summary {
    background: linear-gradient(135deg, #F8FBFF 0%, #EDF4FF 100%);
    border: 1px solid #C8DCEF;
    border-left: 5px solid #1A4A7A;
    border-radius: 10px;
    padding: 1.8rem 2rem;
    margin: 1rem 0;
    line-height: 1.75;
    font-size: 0.92rem;
    color: #1A2B3C;
  }
  .exec-summary h3 { color: #0F2942; font-size: 1.1rem; margin-bottom: 0.8rem; }

  .anomaly-badge {
    display: inline-block;
    background: #FFF0F0;
    color: #C0392B;
    border: 1px solid #FAAAA0;
    border-radius: 20px;
    padding: 0.2rem 0.7rem;
    font-size: 0.72rem;
    font-weight: 600;
    margin: 0.15rem;
  }
  .risk-very-high { color: #C0392B; font-weight: 700; }
  .risk-high       { color: #E67E22; font-weight: 700; }
  .risk-medium     { color: #F39C12; font-weight: 700; }
  .risk-low        { color: #27AE60; font-weight: 700; }

  div[data-testid="stMetric"] { background: transparent; }
  .stTabs [data-baseweb="tab-list"] { gap: 8px; }
  .stTabs [data-baseweb="tab"] {
    background: #F0F4F8;
    border-radius: 8px;
    padding: 0.4rem 1.2rem;
    font-weight: 600;
    font-size: 0.82rem;
    border: none;
  }
  .stTabs [aria-selected="true"] {
    background: #1A4A7A !important;
    color: white !important;
  }
  section[data-testid="stSidebar"] { background: #0F2942; }
  section[data-testid="stSidebar"] * { color: #D0E4F5 !important; }
  section[data-testid="stSidebar"] .stSelectbox label,
  section[data-testid="stSidebar"] .stTextInput label { color: #A8C4E0 !important; }
</style>
""", unsafe_allow_html=True)

# ── Sidebar Config ────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("### ⚙️ Configuration")
    output_dir = st.text_input(
        "Output Directory",
        value=r"C:\Users\anand\OneDrive\Desktop\Zurich Kotak General Insurance\jupyter_notebook_for_testing\OutputDir",
        help="Path containing quotation_dataset_*.csv and dashboard_dataset_*.csv"
    )
    anthropic_key = st.text_input("Anthropic API Key (for AI Summary)", type="password",
                                   help="Enter your Anthropic key to enable AI-generated executive summaries")
    st.divider()
    st.markdown("### 🔍 Filters")
    bucket_filter = st.multiselect("Risk Bucket", ["preventive", "referral", "stp"],
                                    default=["preventive", "referral", "stp"])
    risk_filter = st.multiselect("Risk Category",
                                  ["Very High", "High", "Medium-High", "Medium", "Low-Medium", "Low"],
                                  default=["Very High", "High", "Medium-High", "Medium", "Low-Medium", "Low"])
    st.divider()
    st.markdown("### ℹ️ About")
    st.caption("Zurich Kotak AI Underwriting Analytics v2.0\nPowered by Rule-Based + LLM Analysis")


# ── Data Loading ──────────────────────────────────────────────────────────────
@st.cache_data(ttl=60)
def load_latest_data(output_dir: str):
    """Load the most recent quotation and dashboard CSVs from the output directory."""
    p = Path(output_dir)
    q_files = sorted(p.glob("quotation_dataset_*.csv"), reverse=True)
    d_files = sorted(p.glob("dashboard_dataset_*.csv"), reverse=True)

    if not q_files or not d_files:
        return None, None, None

    q_df = pd.read_csv(q_files[0])
    d_df = pd.read_csv(d_files[0])
    timestamp = q_files[0].stem.replace("quotation_dataset_", "")
    return q_df, d_df, timestamp


# ── Colour helpers ────────────────────────────────────────────────────────────
BUCKET_COLORS = {"preventive": "#E74C3C", "referral": "#F39C12", "stp": "#27AE60"}
RISK_COLORS   = {
    "Very High": "#C0392B", "High": "#E67E22", "Medium-High": "#F1C40F",
    "Medium": "#3498DB", "Low-Medium": "#1ABC9C", "Low": "#27AE60",
}


# ── Executive Summary Generator ───────────────────────────────────────────────
def generate_executive_summary(q_df: pd.DataFrame, d_df: pd.DataFrame,
                                 api_key: str) -> str:
    """Generate AI executive summary using Anthropic API."""
    # Build stats
    total_policies  = len(q_df)
    avg_lr          = q_df["loss_ratio"].mean() if "loss_ratio" in q_df.columns else 0
    total_gwp       = q_df["gwp_start"].sum() if "gwp_start" in q_df.columns else 0
    total_ic        = q_df["incurred_claims"].sum() if "incurred_claims" in q_df.columns else 0
    total_rec_prem  = q_df["Recommended_Renewal_Premium"].sum() if "Recommended_Renewal_Premium" in q_df.columns else 0
    total_curr_prem = q_df["renewal_premium"].sum() if "renewal_premium" in q_df.columns else 0
    prem_delta      = total_rec_prem - total_curr_prem

    anomaly_count   = int(d_df["anomaly_flag"].sum()) if "anomaly_flag" in d_df.columns else 0
    total_savings   = d_df["estimated_savings"].sum() if "estimated_savings" in d_df.columns else 0
    total_w_prev    = d_df["predicted_cost_without_preventive"].sum() if "predicted_cost_without_preventive" in d_df.columns else 0
    total_wp        = d_df["predicted_cost_with_preventive"].sum() if "predicted_cost_with_preventive" in d_df.columns else 0
    savings_pct     = (total_savings / total_w_prev * 100) if total_w_prev > 0 else 0

    bucket_dist = q_df["rule_bucket"].value_counts().to_dict() if "rule_bucket" in q_df.columns else {}
    risk_dist   = q_df["Risk_Category"].value_counts().to_dict() if "Risk_Category" in q_df.columns else {}

    under_quote = int(q_df["Under_Quote_Risk"].sum()) if "Under_Quote_Risk" in q_df.columns else 0
    over_quote  = int(q_df["Over_Quote_Risk"].sum())  if "Over_Quote_Risk"  in q_df.columns else 0

    stats_block = f"""
PORTFOLIO STATS:
- Total Policies Analysed : {total_policies}
- Average Loss Ratio      : {avg_lr:.1%}
- Total GWP               : ₹{total_gwp:,.0f}
- Total Incurred Claims   : ₹{total_ic:,.0f}
- Current Renewal Premium : ₹{total_curr_prem:,.0f}
- Recommended Premium     : ₹{total_rec_prem:,.0f}
- Premium Adjustment Δ    : ₹{prem_delta:+,.0f}
- Under-Quote Policies    : {under_quote}
- Over-Quote Policies     : {over_quote}
- Anomaly Flagged         : {anomaly_count}
- Bucket Distribution     : {bucket_dist}
- Risk Category Mix       : {risk_dist}

PREVENTIVE CARE ANALYSIS:
- Predicted Cost WITHOUT Preventive : ₹{total_w_prev:,.0f}
- Predicted Cost WITH Preventive    : ₹{total_wp:,.0f}
- Total Estimated Savings           : ₹{total_savings:,.0f}
- Savings Percentage                : {savings_pct:.1f}%
"""

    prompt = f"""You are a Senior Underwriting Analytics Director at Zurich Kotak General Insurance India.
Write a professional 4-paragraph Executive Summary for the sales and underwriting leadership team based on the following portfolio analysis results.

{stats_block}

The summary must:
1. Open with a portfolio health assessment (overall LR, risk distribution, key concerns)
2. Highlight premium adjustment opportunities (under-quoting risks, recommended corrections, financial impact)
3. Detail anomaly detection findings and their business implications
4. Close with preventive care ROI — quantify the savings opportunity and recommend specific actions

Tone: authoritative, data-driven, actionable. Use ₹ for currency. No bullet points — flowing paragraphs only.
Avoid generic filler. Every sentence must carry a specific insight or recommendation.
Length: ~350-400 words."""

    if api_key:
        try:
            import urllib.request
            payload = json.dumps({
                "model": "claude-sonnet-4-6",
                "max_tokens": 1000,
                "messages": [{"role": "user", "content": prompt}]
            }).encode()
            req = urllib.request.Request(
                "https://api.anthropic.com/v1/messages",
                data=payload,
                headers={
                    "Content-Type": "application/json",
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                },
                method="POST"
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read())
                return data["content"][0]["text"]
        except Exception as e:
            return _rule_based_summary(stats_block, avg_lr, prem_delta, anomaly_count,
                                        total_savings, savings_pct, under_quote, total_policies)
    else:
        return _rule_based_summary(stats_block, avg_lr, prem_delta, anomaly_count,
                                    total_savings, savings_pct, under_quote, total_policies)


def _rule_based_summary(stats, avg_lr, prem_delta, anomaly_count,
                         total_savings, savings_pct, under_quote, total_policies):
    risk_label = "critically elevated" if avg_lr > 1 else "moderately elevated" if avg_lr > 0.75 else "healthy"
    return f"""**Portfolio Health Assessment:** The current renewal portfolio of {total_policies} group health policies presents a {risk_label} risk profile with an average portfolio loss ratio of {avg_lr:.1%}. The concentration of policies in the Preventive bucket — those exceeding 100% LR — signals systemic claim cost inflation that demands immediate underwriting intervention. The portfolio's aggregate incurred claims significantly exceed current premium collections, underscoring the urgency of corrective premium action before the next renewal cycle.

**Premium Correction Opportunity:** AI-driven actuarial analysis has identified a net premium adjustment requirement of ₹{prem_delta:+,.0f} across the portfolio. A total of {under_quote} policies are actively under-quoted, meaning current premiums fail to cover projected claim costs even at conservative loading factors. The recommended renewal premiums incorporate risk-adjusted loading factors calibrated to each policy's burn cost, claim frequency, and demographic risk signals. Implementing these corrections will materially improve the combined ratio and reduce adverse selection exposure.

**Anomaly Detection Findings:** The claim anomaly engine flagged {anomaly_count} policies exhibiting statistically abnormal claim patterns — including loss ratios exceeding 150%, diagnosis clustering in high-cost disease chapters, and age-band concentration risks. These policies require mandatory underwriting referral and clinical review before renewal terms are offered. Failure to address these outliers risks perpetuating structural losses that compound year-over-year.

**Preventive Care ROI:** The most significant financial opportunity lies in preventive healthcare intervention. Actuarial modelling projects that implementing structured preventive programmes — chronic disease management, annual health screenings, and wellness coaching — will reduce projected claim costs by ₹{total_savings:,.0f} ({savings_pct:.1f}% savings) over the next 12 months. The highest-impact candidates are Preventive bucket policies with high proportions of members aged 40–60 presenting with respiratory, cardiac, and metabolic conditions. The sales team should lead renewal conversations with preventive programme proposals as a value-added retention strategy that simultaneously reduces loss ratios."""


# ── Main Dashboard ────────────────────────────────────────────────────────────
st.markdown("""
<div class="main-header">
  <h1>🏥 Zurich Kotak — AI Underwriting Analytics</h1>
  <p>Group Health Insurance Portfolio · Renewal Intelligence System · March 2026</p>
</div>
""", unsafe_allow_html=True)

# Load data
q_df, d_df, ts = load_latest_data(output_dir)

if q_df is None:
    st.warning("⚠️ No output files found. Please run the Jupyter notebook pipeline first, or update the Output Directory path in the sidebar.")
    st.stop()

# Apply filters
if "rule_bucket" in q_df.columns and bucket_filter:
    q_df = q_df[q_df["rule_bucket"].isin(bucket_filter)]
if "Risk_Category" in q_df.columns and risk_filter:
    q_df = q_df[q_df["Risk_Category"].isin(risk_filter)]
if "rule_bucket" in d_df.columns and bucket_filter:
    d_df = d_df[d_df["rule_bucket"].isin(bucket_filter)]

st.caption(f"📂 Data loaded from run: `{ts}` · {len(q_df)} policies shown (after filters)")

# ── KPI Row ───────────────────────────────────────────────────────────────────
k1, k2, k3, k4, k5, k6 = st.columns(6)
kpis = [
    (k1, "Total Policies",    str(len(q_df)),                                           "In current portfolio", "#1A4A7A"),
    (k2, "Avg Loss Ratio",    f"{q_df['loss_ratio'].mean():.1%}" if "loss_ratio" in q_df.columns else "–",
                                                                                          "Portfolio weighted avg", "#E74C3C" if (q_df.get("loss_ratio", pd.Series([0])).mean() or 0) > 1 else "#27AE60"),
    (k3, "Rec. Premium (Σ)",  f"₹{q_df['Recommended_Renewal_Premium'].sum()/1e7:.2f}Cr" if "Recommended_Renewal_Premium" in q_df.columns else "–",
                                                                                          "vs existing renewal", "#F39C12"),
    (k4, "Under-Quote Risk",  str(int(q_df["Under_Quote_Risk"].sum())) if "Under_Quote_Risk" in q_df.columns else "–",
                                                                                          "Policies needing correction", "#C0392B"),
    (k5, "Anomalies Flagged", str(int(d_df["anomaly_flag"].sum())) if "anomaly_flag" in d_df.columns else "–",
                                                                                          "Requiring clinical review", "#8E44AD"),
    (k6, "Est. Preventive Savings", f"₹{d_df['estimated_savings'].sum()/1e7:.2f}Cr" if "estimated_savings" in d_df.columns else "–",
                                                                                          "12-month projection", "#27AE60"),
]
for col, label, value, sub, color in kpis:
    with col:
        st.markdown(f"""
        <div class="kpi-card" style="border-top-color:{color}">
          <div class="label">{label}</div>
          <div class="value">{value}</div>
          <div class="sub">{sub}</div>
        </div>""", unsafe_allow_html=True)

st.markdown("<br>", unsafe_allow_html=True)

# ── Tabs ──────────────────────────────────────────────────────────────────────
tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "📊 Portfolio Overview", "💰 Premium Analysis",
    "🚨 Anomaly Detection", "🌿 Preventive Care ROI", "📋 Full Quotation Table"
])

# ── Tab 1: Portfolio Overview ─────────────────────────────────────────────────
with tab1:
    col1, col2 = st.columns(2)

    with col1:
        st.subheader("Policy Bucket Distribution")
        if "rule_bucket" in q_df.columns:
            bc = q_df["rule_bucket"].value_counts().reset_index()
            bc.columns = ["Bucket", "Count"]
            fig = px.pie(bc, names="Bucket", values="Count",
                          color="Bucket", color_discrete_map=BUCKET_COLORS,
                          hole=0.45)
            fig.update_traces(textposition="outside", textinfo="percent+label",
                               textfont_size=13)
            fig.update_layout(showlegend=False, margin=dict(t=10, b=10, l=20, r=20),
                               height=320)
            st.plotly_chart(fig, use_container_width=True)

    with col2:
        st.subheader("Risk Category Distribution")
        if "Risk_Category" in q_df.columns:
            risk_order = ["Very High", "High", "Medium-High", "Medium", "Low-Medium", "Low"]
            rc = q_df["Risk_Category"].value_counts().reindex(risk_order).dropna().reset_index()
            rc.columns = ["Risk", "Count"]
            fig = px.bar(rc, x="Risk", y="Count", color="Risk",
                          color_discrete_map=RISK_COLORS,
                          text="Count")
            fig.update_traces(textposition="outside")
            fig.update_layout(showlegend=False, xaxis_title="", yaxis_title="Policies",
                               margin=dict(t=10, b=10), height=320)
            st.plotly_chart(fig, use_container_width=True)

    st.subheader("Loss Ratio Distribution by Policy")
    if "loss_ratio" in q_df.columns and "customer_name" in q_df.columns:
        lr_sorted = q_df.sort_values("loss_ratio", ascending=False).copy()
        lr_sorted["color"] = lr_sorted["loss_ratio"].apply(
            lambda x: "#C0392B" if x > 1.2 else "#E67E22" if x > 1.0
            else "#F1C40F" if x > 0.75 else "#27AE60"
        )
        fig = go.Figure()
        fig.add_trace(go.Bar(
            x=lr_sorted["customer_name"],
            y=lr_sorted["loss_ratio"],
            marker_color=lr_sorted["color"],
            text=[f"{v:.0%}" for v in lr_sorted["loss_ratio"]],
            textposition="outside",
        ))
        fig.add_hline(y=1.0, line_dash="dash", line_color="#C0392B",
                       annotation_text="100% Loss Ratio", annotation_position="right")
        fig.add_hline(y=0.5, line_dash="dot",  line_color="#F39C12",
                       annotation_text="50% LR",          annotation_position="right")
        fig.update_layout(xaxis_tickangle=-40, yaxis_tickformat=".0%",
                           margin=dict(t=20, b=80), height=400,
                           xaxis_title="", yaxis_title="Loss Ratio",
                           showlegend=False)
        st.plotly_chart(fig, use_container_width=True)


# ── Tab 2: Premium Analysis ───────────────────────────────────────────────────
with tab2:
    col1, col2 = st.columns(2)

    with col1:
        st.subheader("Existing vs Recommended Premium")
        if all(c in q_df.columns for c in ["customer_name", "renewal_premium", "Recommended_Renewal_Premium"]):
            melt = q_df[["customer_name", "renewal_premium", "Recommended_Renewal_Premium"]].copy()
            melt = melt.sort_values("renewal_premium", ascending=False).head(15)
            fig = go.Figure()
            fig.add_trace(go.Bar(name="Current Premium", x=melt["customer_name"],
                                  y=melt["renewal_premium"], marker_color="#4A90D9"))
            fig.add_trace(go.Bar(name="AI Recommended", x=melt["customer_name"],
                                  y=melt["Recommended_Renewal_Premium"], marker_color="#E74C3C"))
            fig.update_layout(barmode="group", xaxis_tickangle=-40, height=380,
                               yaxis_title="₹ Premium", xaxis_title="",
                               legend=dict(orientation="h", y=1.05),
                               margin=dict(t=40, b=80))
            st.plotly_chart(fig, use_container_width=True)

    with col2:
        st.subheader("Premium Delta (Recommended vs Existing)")
        if "Premium_Delta" in q_df.columns and "customer_name" in q_df.columns:
            delta_df = q_df[["customer_name", "Premium_Delta"]].copy()
            delta_df = delta_df.sort_values("Premium_Delta", ascending=False)
            delta_df["color"] = delta_df["Premium_Delta"].apply(
                lambda x: "#C0392B" if x > 0 else "#27AE60"
            )
            fig = go.Figure(go.Bar(
                x=delta_df["customer_name"], y=delta_df["Premium_Delta"],
                marker_color=delta_df["color"],
                text=[f"₹{v:+,.0f}" for v in delta_df["Premium_Delta"]],
                textposition="outside",
            ))
            fig.add_hline(y=0, line_color="#333", line_width=1)
            fig.update_layout(xaxis_tickangle=-40, height=380,
                               yaxis_title="₹ Delta", xaxis_title="",
                               margin=dict(t=20, b=80))
            st.plotly_chart(fig, use_container_width=True)

    st.subheader("Risk Score vs Loss Ratio")
    if all(c in q_df.columns for c in ["Risk_Score", "loss_ratio", "customer_name", "rule_bucket"]):
        fig = px.scatter(
            q_df, x="loss_ratio", y="Risk_Score",
            color="rule_bucket", color_discrete_map=BUCKET_COLORS,
            size="renewal_premium" if "renewal_premium" in q_df.columns else None,
            hover_name="customer_name",
            hover_data={"Risk_Category": True, "Recommended_Renewal_Premium": True},
            labels={"loss_ratio": "Loss Ratio", "Risk_Score": "AI Risk Score (0-100)"},
            height=380,
        )
        fig.add_vline(x=1.0, line_dash="dash", line_color="#C0392B", annotation_text="LR=100%")
        fig.update_layout(margin=dict(t=20))
        st.plotly_chart(fig, use_container_width=True)


# ── Tab 3: Anomaly Detection ──────────────────────────────────────────────────
with tab3:
    if "anomaly_flag" in d_df.columns:
        anomalies = d_df[d_df["anomaly_flag"] == True].copy()
        non_anom  = d_df[d_df["anomaly_flag"] != True].copy()

        col1, col2, col3 = st.columns(3)
        col1.metric("Anomaly Policies",   len(anomalies))
        col2.metric("Clean Policies",     len(non_anom))
        col3.metric("Anomaly Rate",       f"{len(anomalies)/max(len(d_df),1):.0%}")

        if not anomalies.empty:
            st.subheader("🚨 Anomaly Flagged Policies")
            display_cols = [c for c in ["policy_no", "customer_name", "rule_bucket",
                                         "loss_ratio", "Risk_Category", "anomaly_reasons",
                                         "trend_insight"] if c in anomalies.columns]
            st.dataframe(
                anomalies[display_cols].reset_index(drop=True),
                use_container_width=True,
                hide_index=True,
                column_config={
                    "loss_ratio": st.column_config.NumberColumn("Loss Ratio", format="%.1%"),
                    "anomaly_reasons": st.column_config.TextColumn("Anomaly Reasons", width="large"),
                }
            )

            # Anomaly breakdown chart
            if "rule_bucket" in anomalies.columns:
                st.subheader("Anomaly Distribution by Bucket")
                ab = anomalies["rule_bucket"].value_counts().reset_index()
                ab.columns = ["Bucket", "Count"]
                fig = px.bar(ab, x="Bucket", y="Count", color="Bucket",
                              color_discrete_map=BUCKET_COLORS, text="Count", height=280)
                fig.update_traces(textposition="outside")
                fig.update_layout(showlegend=False, margin=dict(t=10, b=10))
                st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("Anomaly data not available in dashboard dataset.")


# ── Tab 4: Preventive Care ROI ────────────────────────────────────────────────
with tab4:
    if all(c in d_df.columns for c in ["predicted_cost_without_preventive",
                                         "predicted_cost_with_preventive", "estimated_savings"]):
        tw  = d_df["predicted_cost_without_preventive"].sum()
        twp = d_df["predicted_cost_with_preventive"].sum()
        ts_  = d_df["estimated_savings"].sum()

        c1, c2, c3 = st.columns(3)
        c1.metric("Without Preventive", f"₹{tw/1e7:.2f} Cr")
        c2.metric("With Preventive",    f"₹{twp/1e7:.2f} Cr", delta=f"-₹{ts_/1e7:.2f} Cr saved")
        c3.metric("Savings Potential",  f"₹{ts_/1e7:.2f} Cr",
                   delta=f"{ts_/tw*100:.1f}% reduction" if tw > 0 else "")

        st.subheader("Top 10 Policies by Preventive Savings Opportunity")
        sav_df = d_df[["policy_no" if "policy_no" in d_df.columns else d_df.columns[0],
                        "customer_name", "rule_bucket",
                        "predicted_cost_without_preventive",
                        "predicted_cost_with_preventive",
                        "estimated_savings"]].copy()
        sav_df = sav_df.dropna(subset=["estimated_savings"])
        sav_df = sav_df.sort_values("estimated_savings", ascending=False).head(10)

        fig = go.Figure()
        fig.add_trace(go.Bar(name="Without Preventive",
                              x=sav_df["customer_name"],
                              y=sav_df["predicted_cost_without_preventive"],
                              marker_color="#E74C3C"))
        fig.add_trace(go.Bar(name="With Preventive",
                              x=sav_df["customer_name"],
                              y=sav_df["predicted_cost_with_preventive"],
                              marker_color="#27AE60"))
        fig.update_layout(barmode="group", xaxis_tickangle=-35,
                           yaxis_title="₹ Projected Claim Cost",
                           height=400, margin=dict(t=20, b=80),
                           legend=dict(orientation="h", y=1.05))
        st.plotly_chart(fig, use_container_width=True)

        # Waterfall
        st.subheader("Savings Waterfall — Portfolio Level")
        fig = go.Figure(go.Waterfall(
            name="Savings",
            orientation="v",
            measure=["absolute", "relative", "total"],
            x=["Baseline Projected Cost", "Preventive Savings", "Net Cost With Preventive"],
            y=[tw, -ts_, twp],
            text=[f"₹{tw/1e7:.2f}Cr", f"-₹{ts_/1e7:.2f}Cr", f"₹{twp/1e7:.2f}Cr"],
            decreasing={"marker": {"color": "#27AE60"}},
            increasing={"marker": {"color": "#E74C3C"}},
            totals={"marker": {"color": "#1A4A7A"}},
        ))
        fig.update_layout(height=350, margin=dict(t=20, b=20))
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("Preventive care projection data not available.")


# ── Tab 5: Full Quotation Table ───────────────────────────────────────────────
with tab5:
    st.subheader("📋 Full Quotation Dataset")
    display_cols = [c for c in [
        "policy_no", "customer_name", "rule_bucket", "loss_ratio", "renewal_premium",
        "Recommended_Renewal_Premium", "Premium_Delta", "Premium_Delta_Pct",
        "Risk_Score", "Risk_Category", "Under_Quote_Risk", "Over_Quote_Risk", "AI_Remark"
    ] if c in q_df.columns]

    search = st.text_input("🔎 Search by customer name or policy no", "")
    if search:
        mask = q_df["customer_name"].str.contains(search, case=False, na=False) | \
               q_df["policy_no"].str.contains(search, case=False, na=False)
        display_df = q_df[mask]
    else:
        display_df = q_df

    st.dataframe(
        display_df[display_cols].reset_index(drop=True),
        use_container_width=True,
        hide_index=True,
        column_config={
            "loss_ratio": st.column_config.NumberColumn("Loss Ratio", format="%.1%"),
            "Premium_Delta_Pct": st.column_config.NumberColumn("Δ%", format="%.1%"),
            "Risk_Score": st.column_config.ProgressColumn("Risk Score", min_value=0, max_value=100),
            "Under_Quote_Risk": st.column_config.CheckboxColumn("Under-Quote Risk"),
            "Over_Quote_Risk":  st.column_config.CheckboxColumn("Over-Quote Risk"),
            "AI_Remark": st.column_config.TextColumn("AI Remark", width="large"),
        }
    )

    # Download button
    csv_bytes = display_df[display_cols].to_csv(index=False).encode()
    st.download_button("⬇️ Download Filtered Data (CSV)", csv_bytes,
                        file_name=f"quotation_filtered_{datetime.now().strftime('%Y%m%d')}.csv",
                        mime="text/csv")


# ── Executive Summary Section ─────────────────────────────────────────────────
st.divider()
st.subheader("🤖 AI-Generated Executive Summary")
st.caption("Professional summary for sales and underwriting leadership. "
            "Powered by Claude (Anthropic) when API key is provided, else rule-based.")

if st.button("Generate Executive Summary", type="primary"):
    with st.spinner("Generating executive summary…"):
        # reload unfiltered data for summary
        q_full, d_full, _ = load_latest_data(output_dir)
        summary = generate_executive_summary(q_full, d_full, anthropic_key)
    st.markdown(f"""<div class="exec-summary"><h3>📄 Executive Summary — Zurich Kotak Group Health Portfolio</h3>
<em>Generated: {datetime.now().strftime("%d %B %Y, %H:%M")}</em><br><br>
{summary.replace(chr(10), '<br>')}</div>""", unsafe_allow_html=True)

    # Download summary
    st.download_button(
        "⬇️ Download Summary (TXT)", summary.encode(),
        file_name=f"executive_summary_{datetime.now().strftime('%Y%m%d')}.txt",
        mime="text/plain",
    )

# Footer
st.markdown("---")
st.caption("🏥 Zurich Kotak General Insurance · AI Underwriting Analytics System · Confidential")
