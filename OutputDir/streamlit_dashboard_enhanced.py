
import os, json, time, pandas as pd, numpy as np
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go
import re as _re
from pathlib import Path
from datetime import datetime

st.set_page_config(page_title="Zurich Kotak AI Underwriting", layout="wide", page_icon="\u2665")

# ── Custom CSS ─────────────────────────────────────────────────────────────
st.markdown("""
<style>
  .section-heading { color:#1A4A7A; font-weight:700; font-size:1.05rem; margin:16px 0 6px; }
  .sub-heading { color:#374151; font-weight:600; font-size:0.92rem; margin:10px 0 4px; }
  .ai-explain { background:#FFFBEB; border:1px solid #F59E0B; border-radius:6px;
                padding:10px 14px; font-size:0.82rem; margin-top:6px; line-height:1.6; }
</style>
""", unsafe_allow_html=True)

# ── Sidebar ────────────────────────────────────────────────────────────────
with st.sidebar:
    st.title("\u2665 Zurich Kotak")
    output_dir = st.text_input("Output Directory", value=r"{OUTPUT_DIR}")
    api_key = st.text_input("Anthropic API Key", type="password")
    bucket_filter = st.multiselect("Bucket Filter", ["preventive","referral","stp"],
                                   default=["preventive","referral","stp"])
    st.divider()
    st.caption("v2.0 Enhanced Dashboard")

# ── Data ──────────────────────────────────────────────────────────────────
@st.cache_data(ttl=60)
def load(od):
    p = Path(od)
    qf = sorted(p.glob("quotation_dataset_*.csv"), reverse=True)
    df = sorted(p.glob("dashboard_dataset_*.csv"), reverse=True)
    if not qf or not df: return None, None
    return pd.read_csv(qf[0]), pd.read_csv(df[0])

q_df, d_df = load(output_dir)
if q_df is None:
    st.error("No output files found. Run the notebook pipeline first.")
    st.stop()

# Merge for combined view
merge_cols = [c for c in d_df.columns if c not in q_df.columns] + ["policy_no"]
if "policy_no" in d_df.columns and "policy_no" in q_df.columns:
    combined_df = q_df.merge(d_df[merge_cols], on="policy_no", how="left")
else:
    combined_df = q_df.copy()

# Apply bucket filter
if bucket_filter and "rule_bucket" in q_df.columns:
    q_filt    = q_df[q_df["rule_bucket"].isin(bucket_filter)]
    d_filt    = d_df[d_df["rule_bucket"].isin(bucket_filter)] if "rule_bucket" in d_df.columns else d_df
    comb_filt = combined_df[combined_df["rule_bucket"].isin(bucket_filter)] if "rule_bucket" in combined_df.columns else combined_df
else:
    q_filt = q_df; d_filt = d_df; comb_filt = combined_df

BUCKET_COLORS = {"preventive":"#E74C3C","referral":"#F39C12","stp":"#27AE60"}

# ── Header ─────────────────────────────────────────────────────────────────
st.title("\u2665 Zurich Kotak \u2014 AI Underwriting Analytics")
st.caption(f"Portfolio as of {datetime.now().strftime('%d %b %Y')} \u00b7 {len(q_filt)} policies filtered | {len(q_df)} total")

# ── KPIs ───────────────────────────────────────────────────────────────────
c1,c2,c3,c4,c5,c6 = st.columns(6)
c1.metric("Policies", len(q_filt))
c2.metric("Avg LR",  f"{q_filt['loss_ratio'].mean():.1%}" if "loss_ratio" in q_filt.columns else "-")
c3.metric("Rec. Premium", f"\u20b9{q_filt['Recommended_Renewal_Premium'].sum()/1e7:.2f}Cr" if "Recommended_Renewal_Premium" in q_filt.columns else "-")
c4.metric("Under-Quote", int(q_filt["Under_Quote_Risk"].sum()) if "Under_Quote_Risk" in q_filt.columns else "-")
c5.metric("Anomalies",   int(d_filt["anomaly_flag"].sum()) if "anomaly_flag" in d_filt.columns else "-")
c6.metric("Savings Pot.", f"\u20b9{d_filt['estimated_savings'].sum()/1e7:.2f}Cr" if "estimated_savings" in d_filt.columns else "-")

st.divider()

# ── Tabs ───────────────────────────────────────────────────────────────────
tab1,tab2,tab3,tab4,tab5,tab6 = st.tabs([
    "\U0001f4ca Portfolio","\U0001f4b0 Premium Analysis","\u26a0\ufe0f Anomalies",
    "\U0001f33f Preventive ROI","\U0001f4cb Quotation Table","\U0001f916 AI Summary"
])

# ══════════════════════════════════════════════════
# TAB 1 — PORTFOLIO (Portfolio summary + Individual Client)
# ══════════════════════════════════════════════════
with tab1:
    st.markdown("<div class='section-heading'>Portfolio Overview</div>", unsafe_allow_html=True)
    view_mode = st.radio("View Mode", ["Portfolio Summary","Individual Client"],
                         horizontal=True, key="portfolio_view")

    if view_mode == "Portfolio Summary":
        col1,col2 = st.columns(2)
        with col1:
            if "rule_bucket" in q_filt.columns:
                fig = px.pie(q_filt, names="rule_bucket", color="rule_bucket",
                             color_discrete_map=BUCKET_COLORS, hole=0.4,
                             title="Bucket Distribution")
                st.plotly_chart(fig, use_container_width=True)
        with col2:
            if "Risk_Category" in q_filt.columns:
                rc = q_filt["Risk_Category"].value_counts().reset_index()
                rc.columns=["Risk","Count"]
                fig = px.bar(rc, x="Risk", y="Count", color="Risk", title="Risk Distribution")
                st.plotly_chart(fig, use_container_width=True)
        if "loss_ratio" in q_filt.columns:
            fig = px.bar(q_filt.sort_values("loss_ratio",ascending=False),
                         x="customer_name", y="loss_ratio",
                         color="loss_ratio", color_continuous_scale="RdYlGn_r",
                         title="Loss Ratio by Policy")
            fig.add_hline(y=1.0,line_dash="dash",line_color="red",annotation_text="100% LR")
            fig.update_xaxes(tickangle=-40)
            st.plotly_chart(fig, use_container_width=True)

        # Burn Cost vs Preventive Cost — Portfolio
        st.markdown("<div class='sub-heading'>Burn Cost vs Preventive Cost \u2014 Portfolio</div>", unsafe_allow_html=True)
        if "predicted_cost_without_preventive" in comb_filt.columns and "customer_name" in comb_filt.columns:
            bc_df = comb_filt[["customer_name","predicted_cost_without_preventive","predicted_cost_with_preventive"]].dropna()
            if not bc_df.empty:
                melt_bc = bc_df.melt(id_vars="customer_name", var_name="Cost Type", value_name="Amount")
                melt_bc["Cost Type"] = melt_bc["Cost Type"].map({
                    "predicted_cost_without_preventive":"Burn Cost (No Preventive)",
                    "predicted_cost_with_preventive":"Projected Cost (With Preventive)"})
                fig = px.bar(melt_bc, x="customer_name", y="Amount",
                             color="Cost Type", barmode="group",
                             color_discrete_map={
                                 "Burn Cost (No Preventive)":"#EF4444",
                                 "Projected Cost (With Preventive)":"#10B981"},
                             title="Portfolio Burn Cost vs Preventive Programme Cost")
                fig.update_xaxes(tickangle=-40)
                st.plotly_chart(fig, use_container_width=True)

    else:
        # Individual Client view
        if "customer_name" in comb_filt.columns:
            client_list = sorted(comb_filt["customer_name"].dropna().unique().tolist())
            selected_client = st.selectbox("Select Client", client_list, key="client_selector")
            client_row = comb_filt[comb_filt["customer_name"] == selected_client]
            if not client_row.empty:
                row = client_row.iloc[0]
                st.markdown(f"<div class='section-heading'>{selected_client}</div>", unsafe_allow_html=True)
                m1,m2,m3,m4 = st.columns(4)
                m1.metric("Policy No", str(row.get("policy_no","\u2014")))
                m2.metric("Loss Ratio", f"{row.get('loss_ratio',0):.1%}" if pd.notna(row.get("loss_ratio")) else "\u2014")
                m3.metric("Risk Category", str(row.get("Risk_Category","\u2014")))
                m4.metric("Rule Bucket", str(row.get("rule_bucket","\u2014")).upper())

                bc_no  = row.get("predicted_cost_without_preventive", None)
                bc_yes = row.get("predicted_cost_with_preventive", None)
                sav    = row.get("estimated_savings", None)

                if pd.notna(bc_no) and pd.notna(bc_yes):
                    col_l, col_r = st.columns(2)
                    with col_l:
                        st.markdown("<div class='sub-heading'>Burn Cost vs Preventive Cost</div>", unsafe_allow_html=True)
                        fig = go.Figure(go.Bar(
                            x=["Burn Cost (No Preventive)","With Preventive"],
                            y=[bc_no, bc_yes],
                            marker_color=["#EF4444","#10B981"],
                            text=[f"\u20b9{bc_no:,.0f}", f"\u20b9{bc_yes:,.0f}"],
                            textposition="outside"
                        ))
                        fig.update_layout(title="Claim Cost Comparison",
                                          yaxis_title="Amount (\u20b9)", showlegend=False)
                        st.plotly_chart(fig, use_container_width=True)
                    with col_r:
                        st.markdown("<div class='sub-heading'>Client Metrics</div>", unsafe_allow_html=True)
                        st.metric("Burn Cost (No Preventive)", f"\u20b9{bc_no:,.0f}")
                        st.metric("Projected Cost (With Preventive)", f"\u20b9{bc_yes:,.0f}")
                        if pd.notna(sav):
                            st.metric("Estimated Savings", f"\u20b9{sav:,.0f}",
                                      delta=f"{sav/bc_no*100:.1f}% reduction" if bc_no else None)
                        rec_p  = row.get("Recommended_Renewal_Premium")
                        curr_p = row.get("renewal_premium")
                        if pd.notna(rec_p):
                            st.metric("Recommended Premium", f"\u20b9{rec_p:,.0f}")
                        if pd.notna(curr_p):
                            st.metric("Current Renewal Premium", f"\u20b9{curr_p:,.0f}")

                ai_remark = row.get("AI_Remark","")
                if ai_remark and str(ai_remark) not in ("nan",""):
                    st.markdown("<div class='sub-heading'>AI Underwriting Remark</div>", unsafe_allow_html=True)
                    st.info(str(ai_remark))
                prev_rec = row.get("preventive_recommendation","")
                if prev_rec and str(prev_rec) not in ("nan",""):
                    st.markdown("<div class='sub-heading'>Preventive Recommendations</div>", unsafe_allow_html=True)
                    st.success(str(prev_rec))

# ══════════════════════════════════════════════════
# TAB 2 — PREMIUM ANALYSIS (AI explanations on hover + expanders)
# ══════════════════════════════════════════════════
with tab2:
    st.markdown("<div class='section-heading'>Premium Analysis</div>", unsafe_allow_html=True)

    def get_ai_premium_explanation(row_data, chart_type):
        lr    = float(row_data.get("loss_ratio", 0) or 0)
        rec   = float(row_data.get("Recommended_Renewal_Premium", 0) or 0)
        curr  = float(row_data.get("renewal_premium", 0) or 0)
        delta = float(row_data.get("Premium_Delta", rec - curr) or 0)
        risk  = str(row_data.get("Risk_Category", "Medium"))
        bucket = str(row_data.get("rule_bucket", "stp"))
        under  = bool(row_data.get("Under_Quote_Risk", False))
        over   = bool(row_data.get("Over_Quote_Risk", False))
        bc     = float(row_data.get("renewal_burn_cost_per_life", 0) or 0)
        lives  = float(row_data.get("renewal_lives", row_data.get("lives_start", 1)) or 1)
        pct_chg = abs(delta/curr)*100 if curr else 0
        direction = "increase" if delta > 0 else "decrease"

        if chart_type == "comparison":
            loading_type = "upward loading" if delta > 0 else "retention discount"
            quote_flag = ("Under-quoting risk detected \u2014 corrective loading is actuarially required."
                          if under else ("Over-quoted \u2014 discount recommended for retention." if over
                          else "Premium is appropriately calibrated."))
            return (
                f"AI Premium Rationale: The current renewal premium of \u20b9{curr:,.0f} was benchmarked "
                f"against the burn cost of \u20b9{bc:,.0f}/life across {lives:.0f} lives. "
                f"A loss ratio of {lr:.1%} placed this policy in the '{risk}' risk bracket "
                f"({bucket.upper()} bucket), triggering a {loading_type} factor. "
                f"The AI recommended \u20b9{rec:,.0f} \u2014 a net adjustment of \u20b9{abs(delta):,.0f} "
                f"({pct_chg:.1f}% {direction} vs current). "
                f"{quote_flag} "
                f"The recommendation integrates 3-year claim trend, IBNR loading, and demographic risk scoring."
            )
        else:
            sign = "requires upward correction" if delta > 0 else "has downward adjustment potential"
            return (
                f"Delta Explanation: This policy {sign} of \u20b9{abs(delta):,.0f} ({pct_chg:.1f}%). "
                f"Computed by comparing the actuarially loaded recommended premium "
                f"(LR={lr:.1%}, burn cost \u20b9{bc:,.0f}/life, risk='{risk}') against the current renewal. "
                f"A positive delta means the existing quote is insufficient to cover projected claims with adequate margin. "
                f"A negative delta indicates pricing headroom available for competitive discount to improve retention."
            )

    if all(c in q_filt.columns for c in ["customer_name","renewal_premium","Recommended_Renewal_Premium"]):
        top15 = q_filt.sort_values("renewal_premium",ascending=False).head(15).copy()
        hover_map = {row["customer_name"]: get_ai_premium_explanation(row.to_dict(), "comparison")
                     for _, row in top15.iterrows()}
        melt = top15[["customer_name","renewal_premium","Recommended_Renewal_Premium"]].melt(
            id_vars="customer_name", var_name="Type", value_name="Premium")
        melt["AI Explanation"] = melt["customer_name"].map(hover_map)
        fig = px.bar(melt, x="customer_name", y="Premium", color="Type", barmode="group",
                     hover_data={"AI Explanation": True},
                     title="Existing vs AI-Recommended Premium (Top 15 by Volume)",
                     color_discrete_map={"renewal_premium":"#64748B","Recommended_Renewal_Premium":"#1A4A7A"})
        fig.update_traces(hovertemplate="<b>%{x}</b><br>\u20b9%{y:,.0f}<br><br><i>%{customdata[0]}</i><extra></extra>")
        fig.update_xaxes(tickangle=-40)
        st.plotly_chart(fig, use_container_width=True)

        st.markdown("<div class='sub-heading'>\U0001f4a1 AI Explanation per Client (hover on chart or expand below)</div>", unsafe_allow_html=True)
        for _, row in top15.iterrows():
            with st.expander(f"\U0001f4cc {row['customer_name']} \u2014 Premium Rationale"):
                st.markdown(f"<div class='ai-explain'>{get_ai_premium_explanation(row.to_dict(), 'comparison')}</div>",
                            unsafe_allow_html=True)

    st.divider()
    if "Premium_Delta" in q_filt.columns:
        delta_df = q_filt.sort_values("Premium_Delta",ascending=False).copy()
        delta_df["AI Delta Explanation"] = delta_df.apply(
            lambda r: get_ai_premium_explanation(r.to_dict(), "delta"), axis=1)
        fig = px.bar(delta_df, x="customer_name", y="Premium_Delta",
                     color="Premium_Delta", color_continuous_scale="RdBu_r",
                     hover_data={"AI Delta Explanation": True},
                     title="Premium Delta \u2014 AI Recommended vs Current (\u20b9)")
        fig.add_hline(y=0, line_color="black", line_width=1.5)
        fig.update_traces(hovertemplate="<b>%{x}</b><br>\u20b9%{y:,.0f}<br><br><i>%{customdata[0]}</i><extra></extra>")
        fig.update_xaxes(tickangle=-40)
        st.plotly_chart(fig, use_container_width=True)

        st.markdown("<div class='sub-heading'>Delta Explanations per Client</div>", unsafe_allow_html=True)
        for _, row in delta_df.head(10).iterrows():
            with st.expander(f"\U0001f4cc {row['customer_name']} \u2014 Delta: \u20b9{row['Premium_Delta']:+,.0f}"):
                st.markdown(f"<div class='ai-explain'>{get_ai_premium_explanation(row.to_dict(), 'delta')}</div>",
                            unsafe_allow_html=True)

# ══════════════════════════════════════════════════
# TAB 3 — ANOMALIES (Sortable + Intervention Model + Lives + Cost + Savings)
# ══════════════════════════════════════════════════
with tab3:
    st.markdown("<div class='section-heading'>Anomaly Detection &amp; Intervention Planning</div>", unsafe_allow_html=True)

    if "anomaly_flag" in d_filt.columns:
        anoms = d_filt[d_filt["anomaly_flag"]==True].copy()
        st.metric("Anomaly Flagged Policies", len(anoms))

        if not anoms.empty:
            # Merge customer name + lives + risk from quotation df
            if "customer_name" not in anoms.columns and "policy_no" in anoms.columns and "policy_no" in q_filt.columns:
                merge_q = q_filt[["policy_no","customer_name","renewal_lives","Risk_Category"]].drop_duplicates("policy_no")
                anoms = anoms.merge(merge_q, on="policy_no", how="left")

            def intervention_model(row):
                bucket = str(row.get("rule_bucket","stp")).lower()
                lr     = float(row.get("loss_ratio",0) or 0)
                if bucket == "preventive" or lr > 1.2:
                    return "\U0001f534 Mandatory Clinical Review + Wellness Programme"
                elif bucket == "referral" or lr > 1.0:
                    return "\U0001f7e1 Disease Management Referral + Audit"
                return "\U0001f7e2 Enhanced Monitoring + Preventive Screening"

            def fmt_lives(row):
                for col in ["renewal_lives","lives_start","avg_lives"]:
                    v = row.get(col)
                    if pd.notna(v): return int(v)
                return "N/A"

            def fmt_cost(row):
                for col in ["incurred_claims","predicted_cost_without_preventive"]:
                    v = row.get(col)
                    if pd.notna(v): return f"\u20b9{float(v):,.0f}"
                return "N/A"

            def fmt_savings(row):
                sav = row.get("estimated_savings")
                bc  = row.get("predicted_cost_without_preventive")
                if pd.notna(sav) and float(sav) > 0:
                    pct = f" ({float(sav)/float(bc)*100:.1f}% reduction)" if pd.notna(bc) and float(bc) > 0 else ""
                    return f"\u20b9{float(sav):,.0f}{pct}"
                return "Pending preventive analysis"

            anoms["Intervention Model"]          = anoms.apply(intervention_model, axis=1)
            anoms["Lives Affected"]              = anoms.apply(fmt_lives, axis=1)
            anoms["Anomaly Cost"]                = anoms.apply(fmt_cost, axis=1)
            anoms["Expected Savings vs Current"] = anoms.apply(fmt_savings, axis=1)

            # Sort controls
            sort_options = [c for c in ["loss_ratio","estimated_savings","policy_no","customer_name"] if c in anoms.columns]
            if sort_options:
                sort_col = st.selectbox("Sort by", sort_options, key="anom_sort")
                sort_asc = st.radio("Order", ["Descending","Ascending"], horizontal=True, key="anom_order") == "Ascending"
                anoms = anoms.sort_values(sort_col, ascending=sort_asc)

            display_cols = [c for c in [
                "policy_no","customer_name","rule_bucket","loss_ratio","Risk_Category",
                "Intervention Model","Lives Affected","Anomaly Cost",
                "Expected Savings vs Current","anomaly_reasons"
            ] if c in anoms.columns]
            st.dataframe(anoms[display_cols].reset_index(drop=True), use_container_width=True)

            # Intervention breakdown
            int_count = anoms["Intervention Model"].value_counts().reset_index()
            int_count.columns = ["Intervention","Count"]
            fig = px.bar(int_count, x="Intervention", y="Count", color="Intervention",
                         title="Policies by Intervention Model",
                         color_discrete_sequence=["#EF4444","#F59E0B","#10B981"])
            st.plotly_chart(fig, use_container_width=True)

            # Savings chart
            if "estimated_savings" in anoms.columns and "customer_name" in anoms.columns:
                top_sav = anoms.dropna(subset=["estimated_savings"]).sort_values("estimated_savings",ascending=False).head(10)
                if not top_sav.empty:
                    fig = px.bar(top_sav, x="customer_name", y="estimated_savings",
                                 color="Intervention Model",
                                 title="Expected Savings by Anomalous Policy (Top 10)",
                                 color_discrete_sequence=["#EF4444","#F59E0B","#10B981"])
                    fig.update_xaxes(tickangle=-40)
                    st.plotly_chart(fig, use_container_width=True)
        else:
            st.success("\u2705 No anomalies detected in the filtered portfolio.")

# ══════════════════════════════════════════════════
# TAB 4 — PREVENTIVE ROI (Clearly labelled claim cost vs premium ROI)
# ══════════════════════════════════════════════════
with tab4:
    st.markdown("<div class='section-heading'>Preventive Healthcare ROI Analysis</div>", unsafe_allow_html=True)

    st.info(
        "**What these figures represent:**  "
        "All monetary values below show **projected CLAIM COSTS** \u2014 the expected medical expenditure under each scenario. "
        "These are **NOT premium amounts**.  "
        "The *Client ROI on Premium* section shows savings as a percentage of what the client pays in premium, "
        "quantifying the value delivered by preventive programmes."
    )

    if all(c in d_filt.columns for c in ["predicted_cost_without_preventive","predicted_cost_with_preventive","estimated_savings"]):
        tw  = d_filt["predicted_cost_without_preventive"].sum()
        twp = d_filt["predicted_cost_with_preventive"].sum()
        ts  = d_filt["estimated_savings"].sum()

        st.markdown("<div class='sub-heading'>\U0001f4ca Projected Claim Cost Comparison (Portfolio)</div>", unsafe_allow_html=True)
        c1,c2,c3 = st.columns(3)
        c1.metric("\U0001f534 Claim Cost WITHOUT Preventive", f"\u20b9{tw/1e7:.2f}Cr",
                  help="Total expected medical claim cost if no preventive programme is implemented")
        c2.metric("\U0001f7e2 Claim Cost WITH Preventive", f"\u20b9{twp/1e7:.2f}Cr",
                  help="Total expected medical claim cost after preventive programme interventions")
        c3.metric("\U0001f4b0 Estimated Claim Cost Savings", f"\u20b9{ts/1e7:.2f}Cr",
                  delta=f"{ts/tw*100:.1f}% claim reduction" if tw else None,
                  help="Savings = Claim Cost Without Preventive minus Claim Cost With Preventive")

        st.divider()
        st.markdown("<div class='sub-heading'>\U0001f4c8 Client ROI on Premium</div>", unsafe_allow_html=True)
        st.caption("Client ROI = Claim Savings \u00f7 Renewal Premium \u00d7 100% \u2014 showing value returned through preventive care per \u20b9 of premium paid")

        if "renewal_premium" in comb_filt.columns:
            roi_df = comb_filt[["customer_name","renewal_premium","estimated_savings",
                                 "predicted_cost_without_preventive","predicted_cost_with_preventive"]].copy()
            roi_df = roi_df.dropna(subset=["renewal_premium","estimated_savings"])
            roi_df["Client ROI on Premium (%)"] = (roi_df["estimated_savings"] / roi_df["renewal_premium"] * 100).round(1)
            roi_df = roi_df.sort_values("Client ROI on Premium (%)", ascending=False)
            avg_roi = roi_df["Client ROI on Premium (%)"].mean()
            fig = px.bar(roi_df, x="customer_name", y="Client ROI on Premium (%)",
                         color="Client ROI on Premium (%)", color_continuous_scale="Greens",
                         title="Client ROI on Premium \u2014 Preventive Claim Savings as % of Renewal Premium",
                         hover_data={"estimated_savings": ":,.0f"})
            fig.add_hline(y=avg_roi, line_dash="dash", line_color="navy",
                          annotation_text=f"Portfolio Avg: {avg_roi:.1f}%")
            fig.update_xaxes(tickangle=-40)
            st.plotly_chart(fig, use_container_width=True)

        # Top 10
        st.markdown("<div class='sub-heading'>Top 10 \u2014 Claim Cost Savings Opportunity</div>", unsafe_allow_html=True)
        top10 = d_filt.dropna(subset=["estimated_savings"]).sort_values("estimated_savings",ascending=False).head(10)
        if "customer_name" not in top10.columns and "policy_no" in top10.columns:
            top10 = top10.merge(q_filt[["policy_no","customer_name"]].drop_duplicates(), on="policy_no", how="left")
        if "customer_name" in top10.columns and not top10.empty:
            melt_top = top10[["customer_name","predicted_cost_without_preventive","predicted_cost_with_preventive"]].melt(
                id_vars="customer_name", var_name="Scenario", value_name="Claim Cost (\u20b9)")
            melt_top["Scenario"] = melt_top["Scenario"].map({
                "predicted_cost_without_preventive":"Without Preventive (Claim Cost)",
                "predicted_cost_with_preventive":"With Preventive (Claim Cost)"})
            fig = px.bar(melt_top, x="customer_name", y="Claim Cost (\u20b9)",
                         color="Scenario", barmode="group",
                         color_discrete_map={
                             "Without Preventive (Claim Cost)":"#EF4444",
                             "With Preventive (Claim Cost)":"#10B981"},
                         title="Projected Claim Cost: Without vs With Preventive Programme (Top 10)")
            fig.update_xaxes(tickangle=-35)
            st.plotly_chart(fig, use_container_width=True)

# ══════════════════════════════════════════════════
# TAB 5 — QUOTATION TABLE (Filterable + AI Quotation Explanation)
# ══════════════════════════════════════════════════
with tab5:
    st.markdown("<div class='section-heading'>Quotation Table</div>", unsafe_allow_html=True)

    def build_quotation_explanation(row):
        lr      = float(row.get("loss_ratio", 0) or 0)
        lr_ibnr = float(row.get("lr_with_ibnr", lr) or lr)
        bc      = float(row.get("renewal_burn_cost_per_life", 0) or 0)
        lives   = float(row.get("renewal_lives", row.get("lives_start", 1)) or 1)
        curr    = float(row.get("renewal_premium", 0) or 0)
        rec     = float(row.get("Recommended_Renewal_Premium", curr) or curr)
        delta   = float(row.get("Premium_Delta", rec - curr) or 0)
        pct     = abs(float(row.get("Premium_Delta_Pct", delta/curr if curr else 0) or 0))*100
        risk    = str(row.get("Risk_Category","Medium"))
        bucket  = str(row.get("rule_bucket","stp")).upper()
        under   = bool(row.get("Under_Quote_Risk", False))
        over    = bool(row.get("Over_Quote_Risk", False))
        score   = float(row.get("Risk_Score", 50) or 50)
        ic      = float(row.get("incurred_claims", 0) or 0)
        cl_cnt  = row.get("claim_count","N/A")
        cname   = str(row.get("customer_name","this policy"))
        direction = "increase" if delta > 0 else "decrease"
        loading_desc = "upward loading" if delta > 0 else "downward adjustment"
        quote_warn = ("UNDER-QUOTE WARNING: Corrective loading is actuarially mandatory."
                      if under else ("OVER-QUOTE NOTE: Competitive discount is viable." if over
                      else "Premium is within acceptable actuarial range."))
        return (
            f"Quotation Methodology for {cname}: "
            f"Step 1 \u2014 LR Assessment: Effective LR {lr:.1%} (IBNR-adjusted: {lr_ibnr:.1%}), "
            f"rule bucket {bucket}, risk score {score:.1f}/100. "
            f"Step 2 \u2014 Burn Cost Anchor: Per-life burn cost \u20b9{bc:,.0f} across {lives:.0f} lives; "
            f"total incurred claims \u20b9{ic:,.0f} over {cl_cnt} claims. "
            f"Step 3 \u2014 Loading Factor: Risk category '{risk}' triggered {loading_desc}. "
            f"Recommended \u20b9{rec:,.0f} = \u20b9{abs(delta):,.0f} ({pct:.1f}%) {direction} vs current \u20b9{curr:,.0f}. "
            f"Step 4 \u2014 Validation: {quote_warn} "
            f"Final recommendation integrates LR trend, IBNR reserve, burn cost modelling, "
            f"and demographic risk profiling to produce an actuarially defensible quotation."
        )

    if not q_filt.empty:
        q_display = q_filt.copy()
        q_display["AI Quotation Explanation"] = q_display.apply(build_quotation_explanation, axis=1)

        # Filter controls
        st.markdown("<div class='sub-heading'>\U0001f50d Filter &amp; Sort Options</div>", unsafe_allow_html=True)
        fcol1,fcol2,fcol3,fcol4 = st.columns(4)
        with fcol1:
            risk_filter = st.multiselect("Risk Category",
                options=sorted(q_display["Risk_Category"].dropna().unique().tolist()) if "Risk_Category" in q_display.columns else [],
                key="qt_risk")
        with fcol2:
            bucket_f2 = st.multiselect("Bucket",
                options=sorted(q_display["rule_bucket"].dropna().unique().tolist()) if "rule_bucket" in q_display.columns else [],
                key="qt_bucket")
        with fcol3:
            uq_only = st.checkbox("Under-Quoted Only", key="qt_uq")
        with fcol4:
            sort_qt = st.selectbox("Sort by",
                [c for c in ["loss_ratio","Risk_Score","renewal_premium","Premium_Delta"] if c in q_display.columns],
                key="qt_sort")

        qt_df = q_display.copy()
        if risk_filter and "Risk_Category" in qt_df.columns:
            qt_df = qt_df[qt_df["Risk_Category"].isin(risk_filter)]
        if bucket_f2 and "rule_bucket" in qt_df.columns:
            qt_df = qt_df[qt_df["rule_bucket"].isin(bucket_f2)]
        if uq_only and "Under_Quote_Risk" in qt_df.columns:
            qt_df = qt_df[qt_df["Under_Quote_Risk"]==True]
        if sort_qt in qt_df.columns:
            qt_df = qt_df.sort_values(sort_qt, ascending=False)

        show_cols = [c for c in [
            "policy_no","customer_name","rule_bucket","loss_ratio",
            "renewal_premium","Recommended_Renewal_Premium","Premium_Delta","Premium_Delta_Pct",
            "Risk_Score","Risk_Category","Under_Quote_Risk","Over_Quote_Risk",
            "AI_Remark","AI Quotation Explanation"
        ] if c in qt_df.columns]

        st.dataframe(qt_df[show_cols].reset_index(drop=True), use_container_width=True,
                     column_config={
                         "AI Quotation Explanation": st.column_config.TextColumn("AI Quotation Explanation", width="large"),
                         "AI_Remark": st.column_config.TextColumn("AI Remark", width="medium"),
                         "loss_ratio": st.column_config.NumberColumn("Loss Ratio", format="%.1%%"),
                         "Premium_Delta_Pct": st.column_config.NumberColumn("Delta %", format="%.1%%"),
                         "renewal_premium": st.column_config.NumberColumn("Current Premium", format="\u20b9%,.0f"),
                         "Recommended_Renewal_Premium": st.column_config.NumberColumn("Rec. Premium", format="\u20b9%,.0f"),
                         "Premium_Delta": st.column_config.NumberColumn("Delta (\u20b9)", format="\u20b9%+,.0f"),
                         "Risk_Score": st.column_config.NumberColumn("Risk Score", format="%.1f"),
                         "Under_Quote_Risk": st.column_config.CheckboxColumn("Under-Quote"),
                         "Over_Quote_Risk": st.column_config.CheckboxColumn("Over-Quote"),
                     })

        st.divider()
        st.markdown("<div class='sub-heading'>\U0001f4cc Detailed Quotation Explanations per Client</div>", unsafe_allow_html=True)
        for _, row in qt_df.head(20).iterrows():
            cname   = row.get("customer_name", row.get("policy_no","Unknown"))
            rec_p   = float(row.get("Recommended_Renewal_Premium",0) or 0)
            risk_cat = row.get("Risk_Category","")
            with st.expander(f"\U0001f4c4 {cname} | Rec. Premium: \u20b9{rec_p:,.0f} | Risk: {risk_cat}"):
                explanation = str(row.get("AI Quotation Explanation",""))
                steps = explanation.split("Step ")
                for i, part in enumerate(steps):
                    if part.strip():
                        prefix = "" if i == 0 else "Step "
                        st.markdown(f"{prefix}{part.strip()}")
                        if i < len(steps)-1:
                            st.markdown("---")

# ══════════════════════════════════════════════════
# TAB 6 — AI SUMMARY (Structured: Portfolio | Premium | Anomalies | Sales Pitch | Cost Savings | Actions)
# ══════════════════════════════════════════════════
with tab6:
    st.markdown("<div class='section-heading'>\U0001f916 AI Executive Summary</div>", unsafe_allow_html=True)
    st.caption("Structured for Sales Leadership & Underwriting Directors | Zurich Kotak General Insurance")

    if st.button("\U0001f680 Generate AI Executive Summary", type="primary"):
        with st.spinner("Generating structured executive summary..."):
            avg_lr_  = q_filt["loss_ratio"].mean() if "loss_ratio" in q_filt.columns else 0
            tot_rec_ = q_filt["Recommended_Renewal_Premium"].sum() if "Recommended_Renewal_Premium" in q_filt.columns else 0
            tot_cur_ = q_filt["renewal_premium"].sum() if "renewal_premium" in q_filt.columns else 0
            delta_   = tot_rec_ - tot_cur_
            uq_      = int(q_filt["Under_Quote_Risk"].sum()) if "Under_Quote_Risk" in q_filt.columns else 0
            oq_      = int(q_filt["Over_Quote_Risk"].sum())  if "Over_Quote_Risk" in q_filt.columns else 0
            ac_      = int(d_filt["anomaly_flag"].sum())     if "anomaly_flag" in d_filt.columns else 0
            ts_      = d_filt["estimated_savings"].sum()     if "estimated_savings" in d_filt.columns else 0
            tw_      = d_filt["predicted_cost_without_preventive"].sum() if "predicted_cost_without_preventive" in d_filt.columns else 1
            twp_     = d_filt["predicted_cost_with_preventive"].sum()    if "predicted_cost_with_preventive" in d_filt.columns else 1
            sp_      = ts_/tw_*100 if tw_ else 0
            bkt_d    = q_filt["rule_bucket"].value_counts().to_dict() if "rule_bucket" in q_filt.columns else {}
            rsk_d    = q_filt["Risk_Category"].value_counts().to_dict() if "Risk_Category" in q_filt.columns else {}
            tot_gwp_ = q_filt["gwp_start"].sum() if "gwp_start" in q_filt.columns else 0
            tot_ic_  = q_filt["incurred_claims"].sum() if "incurred_claims" in q_filt.columns else 0

            summary_raw = ""
            method = "Rule-Based"

            if api_key:
                import urllib.request, json as _j
                prompt = (
                    f"You are a Senior Underwriting Director at Zurich Kotak. "
                    f"Write a structured Executive Summary with EXACTLY these headings in order. Use \u20b9 for currency.\n"
                    f"Portfolio: {len(q_filt)} policies, avg LR={avg_lr_:.1%}, GWP=\u20b9{tot_gwp_:,.0f}, "
                    f"IC=\u20b9{tot_ic_:,.0f}, curr prem=\u20b9{tot_cur_:,.0f}, rec prem=\u20b9{tot_rec_:,.0f}, "
                    f"adj=\u20b9{delta_:+,.0f}, under-quote={uq_}, over-quote={oq_}, anomalies={ac_}, "
                    f"buckets={bkt_d}, risks={rsk_d}, "
                    f"claims w/o preventive=\u20b9{tw_:,.0f}, w preventive=\u20b9{twp_:,.0f}, "
                    f"savings=\u20b9{ts_:,.0f} ({sp_:.1f}%).\n"
                    f"REQUIRED SECTIONS:\n"
                    f"## 1. Portfolio Health Assessment\n"
                    f"## 2. Premium Correction Opportunities\n"
                    f"## 3. Anomaly Detection Findings\n"
                    f"## 4. Sales Pitch Points\n"
                    f"(5 bullet points starting with \u2022 for the sales team)\n"
                    f"## 5. Cost Savings Achieved in Claims\n"
                    f"(show \u20b9{tw_:,.0f} vs \u20b9{twp_:,.0f}, explain 3 mechanisms, total \u20b9{ts_:,.0f} ({sp_:.1f}%))\n"
                    f"## 6. Recommended Actions\n"
                    f"(IMMEDIATE / SHORT-TERM / MEDIUM-TERM)"
                )
                try:
                    payload = _j.dumps({"model":"claude-sonnet-4-20250514","max_tokens":1400,
                        "messages":[{"role":"user","content":prompt}]}).encode()
                    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=payload,
                        headers={"Content-Type":"application/json","x-api-key":api_key,
                                 "anthropic-version":"2023-06-01"}, method="POST")
                    with urllib.request.urlopen(req, timeout=45) as resp:
                        summary_raw = _j.loads(resp.read())["content"][0]["text"]
                    method = "Claude (Anthropic AI)"
                except Exception as e:
                    st.warning(f"API error: {e}. Using rule-based fallback.")

            if not summary_raw:
                n_prev = bkt_d.get("preventive",0)
                n_vh   = rsk_d.get("Very High",0)
                n_h    = rsk_d.get("High",0)
                rl     = "critically elevated" if avg_lr_>1 else "elevated" if avg_lr_>0.75 else "healthy"
                summary_raw = (
                    f"## 1. Portfolio Health Assessment\n\n"
                    f"The portfolio of {len(q_filt)} group health policies presents a {rl} aggregate risk profile "
                    f"(avg LR {avg_lr_:.1%}). The Preventive bucket ({n_prev} policies) drives deterioration, "
                    f"with {n_vh+n_h} policies rated High or Very High risk. "
                    f"Incurred claims \u20b9{tot_ic_:,.0f} against GWP \u20b9{tot_gwp_:,.0f} demand immediate corrective action.\n\n"
                    f"## 2. Premium Correction Opportunities\n\n"
                    f"Net premium adjustment requirement: \u20b9{delta_:+,.0f}. {uq_} policies are under-quoted \u2014 "
                    f"implementing actuarially calibrated loadings will materially improve the combined ratio. "
                    f"{oq_} policies are over-quoted, presenting retention discount headroom.\n\n"
                    f"## 3. Anomaly Detection Findings\n\n"
                    f"{ac_} policies flagged for abnormal claim patterns (LR outliers, diagnosis clustering, age-band concentration). "
                    f"Mandatory clinical review and underwriting referral required before renewal terms are finalised.\n\n"
                    f"## 4. Sales Pitch Points\n\n"
                    f"\u2022 AI-Powered Precision Pricing: Renewal quotes calibrated to actual burn cost and demographic profile \u2014 not generic benchmarks.\n"
                    f"\u2022 Preventive Care ROI: Claim costs reduced \u20b9{tw_:,.0f} \u2192 \u20b9{twp_:,.0f} \u2014 saving \u20b9{ts_:,.0f} ({sp_:.1f}% reduction).\n"
                    f"\u2022 Proactive Anomaly Management: Early identification of {ac_} anomalous accounts prevents runaway loss ratios.\n"
                    f"\u2022 Transparent Quotation: Every quote includes full AI-generated rationale with IBNR, burn cost, and risk scoring.\n"
                    f"\u2022 Strategic Health Partnership: Chronic disease management and wellness programmes actively improve workforce health outcomes.\n\n"
                    f"## 5. Cost Savings Achieved in Claims\n\n"
                    f"Projected Claim Cost WITHOUT Preventive Programme: \u20b9{tw_:,.0f}\n"
                    f"Projected Claim Cost WITH Preventive Programme: \u20b9{twp_:,.0f}\n"
                    f"Estimated Claim Cost Savings: \u20b9{ts_:,.0f} ({sp_:.1f}% reduction)\n\n"
                    f"Three savings mechanisms: (1) Early Detection \u2014 annual screenings reduce emergency claims 18\u201322%. "
                    f"(2) Chronic Disease Management \u2014 diabetes, hypertension, cardiac programmes lower per-member claim frequency 15\u201325%. "
                    f"(3) Lifestyle Programmes \u2014 vaccination and wellness reduce preventable hospitalisation in the 40\u201360 age band.\n\n"
                    f"## 6. Recommended Actions\n\n"
                    f"1. IMMEDIATE (Week 1\u20132): Issue corrective loading for {uq_} under-quoted policies; "
                    f"initiate clinical review for {ac_} anomaly-flagged accounts.\n"
                    f"2. SHORT-TERM (Month 1): Present preventive ROI proposals to Preventive bucket clients "
                    f"with \u20b9{ts_:,.0f} quantified savings target.\n"
                    f"3. MEDIUM-TERM (Quarter 1): Deploy wellness programmes across High/Very High risk accounts; "
                    f"establish quarterly claim performance reviews with corporate HR teams."
                )

            # Section styling config
            sec_styles = {
                "1": ("#EFF6FF","#1D4ED8","#DBEAFE","\U0001f4ca",""),
                "2": ("#FFF7ED","#C2410C","#FED7AA","\U0001f4b0",""),
                "3": ("#FFF1F2","#BE123C","#FECDD3","\u26a0\ufe0f",""),
                "4": ("#F0FDF4","#15803D","#BBF7D0","\U0001f3af",
                      "<span style='background:#15803D;color:white;font-size:0.65rem;padding:2px 10px;"
                      "border-radius:12px;margin-left:8px'>SALES TEAM</span>"),
                "5": ("#ECFDF5","#047857","#A7F3D0","\U0001f4a1",
                      "<span style='background:#047857;color:white;font-size:0.65rem;padding:2px 10px;"
                      "border-radius:12px;margin-left:8px'>QUANTIFIED IMPACT</span>"),
                "6": ("#F5F3FF","#6D28D9","#DDD6FE","\u2705",""),
            }

            # Header banner
            st.markdown(f"""
<div style='background:linear-gradient(135deg,#0B1E35,#1A4A7A);border-radius:12px;padding:20px 28px;margin-bottom:12px;color:white'>
  <div style='font-size:0.7rem;letter-spacing:3px;opacity:0.7'>ZURICH KOTAK GENERAL INSURANCE</div>
  <div style='font-size:1.4rem;font-weight:900;margin:4px 0'>AI Executive Summary</div>
  <div style='font-size:0.78rem;opacity:0.8'>Generated: {datetime.now().strftime('%d %B %Y %H:%M')} | {method} | {len(q_filt)} policies</div>
  <div style='display:flex;gap:16px;margin-top:12px;flex-wrap:wrap'>
    <span style='background:rgba(255,255,255,0.15);border-radius:6px;padding:6px 12px'>Avg LR: {avg_lr_:.1%}</span>
    <span style='background:rgba(255,255,255,0.15);border-radius:6px;padding:6px 12px'>Adj: \u20b9{delta_:+,.0f}</span>
    <span style='background:rgba(16,185,129,0.35);border-radius:6px;padding:6px 12px;font-weight:700'>Savings: \u20b9{ts_:,.0f} ({sp_:.1f}%)</span>
    <span style='background:rgba(255,255,255,0.15);border-radius:6px;padding:6px 12px'>Anomalies: {ac_}</span>
  </div>
</div>""", unsafe_allow_html=True)

            # Render sections
            for section_ in summary_raw.split("##"):
                if not section_.strip():
                    continue
                lines_ = section_.strip().split("\n", 1)
                heading_ = lines_[0].strip()
                body_    = lines_[1].strip() if len(lines_) > 1 else ""
                snum     = heading_[0] if heading_ and heading_[0].isdigit() else "0"
                cfg_     = sec_styles.get(snum, ("#F9FAFB","#6B7280","#E5E7EB","\u2022",""))
                bg_,bdr_,lt_,icon_,badge_ = cfg_

                body_html_ = body_.replace("\n\n","</p><p style='margin:8px 0'>").replace("\n","<br>")
                body_html_ = _re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", body_html_)
                body_html_ = body_html_.replace("\u2022 ", f"<br><span style='color:{bdr_}'>\u2022</span> ")

                st.markdown(f"""
<div style='background:{bg_};border:1px solid {lt_};border-left:5px solid {bdr_};
            border-radius:10px;padding:16px 22px;margin:8px 0'>
  <div style='display:flex;align-items:center;margin-bottom:8px'>
    <span style='margin-right:6px;font-size:1.1rem'>{icon_}</span>
    <span style='color:{bdr_};font-weight:800;font-size:0.98rem;font-family:Arial,sans-serif'>{heading_}</span>
    {badge_}
  </div>
  <div style='color:#1F2937;line-height:1.85;font-size:0.92rem;font-family:Georgia,serif'>
    <p style='margin:0'>{body_html_}</p>
  </div>
</div>""", unsafe_allow_html=True)

            st.markdown("---")
            st.caption(f"CONFIDENTIAL | Zurich Kotak General Insurance India | {datetime.now().strftime('%d %B %Y')}")
            st.download_button("\u2b07\ufe0f Download Executive Summary",
                               summary_raw.encode(), file_name="executive_summary_zurich_kotak.txt")
