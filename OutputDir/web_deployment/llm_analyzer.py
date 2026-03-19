"""
llm_analyzer.py
===============
Interfaces with the OpenAI API to generate AI-powered underwriting
insights, anomaly flags, preventive healthcare recommendations, and
the AI Remark column for each policy.

Design principles:
  - Single responsibility: one method per analysis task
  - Graceful degradation: if LLM unavailable, fall back to rule-based output
  - Token-efficient: compact prompts, structured JSON responses
"""

import json
import logging
import os
import time
from typing import Any, Dict, Optional

import pandas as pd

logger = logging.getLogger(__name__)

# -------------------------------------------------------------------
# Try to import openai; fail gracefully so unit tests work without key
# -------------------------------------------------------------------
try:
    from openai import OpenAI
    _OPENAI_AVAILABLE = True
except ImportError:
    _OPENAI_AVAILABLE = False
    logger.warning("openai package not installed – LLM will use rule-based fallback.")


class LLMAnalyzer:
    """
    Wraps OpenAI ChatCompletion calls for underwriting analysis tasks.

    All public methods return plain Python dicts that can be directly
    merged into the output DataFrames.
    """

    MODEL = "gpt-4o-mini"  # Cost-effective; swap to gpt-4o for higher quality
    MAX_TOKENS = 900
    TEMPERATURE = 0.2       # Low temperature for consistent, factual output
    MAX_RETRIES = 3
    RETRY_DELAY = 2         # seconds between retries

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.getenv("OPENAI_API_KEY", "")
        self._client = None
        if _OPENAI_AVAILABLE and self.api_key:
            self._client = OpenAI(api_key=self.api_key)
            logger.info("OpenAI client initialised.")
        else:
            logger.warning("LLM running in RULE-BASED FALLBACK mode (no API key / openai not installed).")

    # ------------------------------------------------------------------
    # Use Case 1 – Renewal Risk Assessment
    # ------------------------------------------------------------------

    def analyze_renewal_risk(
        self,
        policy_row: Dict,
        rag_context: str,
    ) -> Dict[str, Any]:
        """
        Generate renewal risk assessment + recommended premium + AI remark.

        Returns
        -------
        dict with keys:
            risk_score (float 0-100), risk_category (str),
            recommended_premium (float), ai_remark (str),
            under_quote_risk (bool), over_quote_risk (bool)
        """
        if not self._client:
            return self._fallback_renewal(policy_row)

        prompt = self._build_renewal_prompt(policy_row, rag_context)
        raw = self._call_llm(prompt, task="renewal_risk")
        return self._parse_renewal_response(raw, policy_row)

    # ------------------------------------------------------------------
    # Use Case 2 – Claim Trend & Anomaly Analysis
    # ------------------------------------------------------------------

    def analyze_claim_trends(
        self,
        policy_row: Dict,
        rag_context: str,
    ) -> Dict[str, Any]:
        """
        Detect claim anomalies, high-risk indicators, and abnormal behaviour.

        Returns
        -------
        dict with keys:
            anomaly_flag (bool), anomaly_reasons (list[str]),
            high_risk_flag (bool), trend_insight (str),
            preventive_recommendation (str),
            predicted_cost_without_preventive (float),
            predicted_cost_with_preventive (float),
            estimated_savings (float)
        """
        if not self._client:
            return self._fallback_claims(policy_row)

        prompt = self._build_claims_prompt(policy_row, rag_context)
        raw = self._call_llm(prompt, task="claim_trends")
        return self._parse_claims_response(raw, policy_row)

    # ------------------------------------------------------------------
    # Internal: Prompt Builders
    # ------------------------------------------------------------------

    def _build_renewal_prompt(self, row: Dict, rag: str) -> str:
        return f"""You are a Senior Health Insurance Underwriting Manager at Zurich Kotak General Insurance India.
Analyse the following group policy and RAG reference data, then return a JSON response ONLY.

POLICY DATA:
  Policy No         : {row.get('policy_no')}
  Customer          : {row.get('customer_name')}
  GWP (Start)       : ₹{row.get('gwp_start', 0):,.0f}
  Lives (Start)     : {row.get('lives_start', 0)}
  Incurred Claims   : ₹{row.get('incurred_claims', 0):,.0f}
  Loss Ratio        : {row.get('loss_ratio', 0):.2%}
  LR with IBNR      : {row.get('lr_with_ibnr', 0):.2%}
  Existing Renewal Premium: ₹{row.get('renewal_premium', 0):,.0f}
  Renewal Burn Cost/Life  : ₹{row.get('renewal_burn_cost_per_life', 0):,.0f}
  Rule Bucket       : {row.get('rule_bucket', 'unknown')}
  Claim Count       : {row.get('claim_count', 0)}

RAG CONTEXT (historical claim & enrollment benchmarks):
{rag}

TASK:
1. Compute a risk score (0–100; 100 = highest risk).
2. Recommend a renewal premium (₹). Explain any loading or discount vs existing renewal premium.
3. Identify if there is an under-quoting or over-quoting risk.
4. Write a professional AI Remark (3–4 sentences) explaining the underwriting reasoning.

Return ONLY valid JSON with this exact schema:
{{
  "risk_score": <float>,
  "risk_category": "<Low|Medium|High|Very High>",
  "recommended_premium": <float>,
  "under_quote_risk": <true|false>,
  "over_quote_risk": <true|false>,
  "ai_remark": "<string>"
}}"""

    def _build_claims_prompt(self, row: Dict, rag: str) -> str:
        return f"""You are a Health Insurance Claim Analytics Expert at Zurich Kotak General Insurance India.
Analyse the policy claim profile and detect trends, anomalies, and preventive care opportunities.

POLICY CLAIM PROFILE:
  Policy No       : {row.get('policy_no')}
  Customer        : {row.get('customer_name')}
  Incurred Claims : ₹{row.get('incurred_claims', 0):,.0f}
  Claim Count     : {row.get('claim_count', 0)}
  Loss Ratio      : {row.get('loss_ratio', 0):.2%}
  Rule Bucket     : {row.get('rule_bucket', 'unknown')}
  Lives           : {row.get('lives_start', 0)}

RAG CONTEXT:
{rag}

TASK:
1. Flag anomalies (repeated diagnoses, age-group clustering, amount outliers).
2. Identify top preventive health recommendations.
3. Estimate claim cost WITHOUT preventive measures (next 12 months).
4. Estimate claim cost WITH preventive measures applied (next 12 months).
5. Compute expected savings.

Return ONLY valid JSON:
{{
  "anomaly_flag": <true|false>,
  "anomaly_reasons": ["<string>", ...],
  "high_risk_flag": <true|false>,
  "trend_insight": "<string>",
  "preventive_recommendation": "<string>",
  "predicted_cost_without_preventive": <float>,
  "predicted_cost_with_preventive": <float>,
  "estimated_savings": <float>
}}"""

    # ------------------------------------------------------------------
    # Internal: LLM Call with Retry
    # ------------------------------------------------------------------

    def _call_llm(self, prompt: str, task: str) -> str:
        for attempt in range(1, self.MAX_RETRIES + 1):
            try:
                response = self._client.chat.completions.create(
                    model=self.MODEL,
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=self.MAX_TOKENS,
                    temperature=self.TEMPERATURE,
                    response_format={"type": "json_object"},
                )
                content = response.choices[0].message.content
                logger.debug(f"LLM [{task}] response: {content[:120]}...")
                return content
            except Exception as e:
                logger.warning(f"LLM attempt {attempt}/{self.MAX_RETRIES} failed for {task}: {e}")
                if attempt < self.MAX_RETRIES:
                    time.sleep(self.RETRY_DELAY * attempt)
        logger.error(f"LLM failed after {self.MAX_RETRIES} attempts for {task}. Using fallback.")
        return ""

    # ------------------------------------------------------------------
    # Internal: Response Parsers
    # ------------------------------------------------------------------

    def _parse_renewal_response(self, raw: str, row: Dict) -> Dict:
        try:
            data = json.loads(raw)
            return {
                "risk_score": float(data.get("risk_score", 50)),
                "risk_category": data.get("risk_category", "Medium"),
                "recommended_premium": float(data.get("recommended_premium",
                                               row.get("renewal_premium", 0))),
                "under_quote_risk": bool(data.get("under_quote_risk", False)),
                "over_quote_risk": bool(data.get("over_quote_risk", False)),
                "ai_remark": str(data.get("ai_remark", "")),
            }
        except (json.JSONDecodeError, TypeError, ValueError) as e:
            logger.warning(f"Failed to parse renewal LLM response: {e}")
            return self._fallback_renewal(row)

    def _parse_claims_response(self, raw: str, row: Dict) -> Dict:
        try:
            data = json.loads(raw)
            return {
                "anomaly_flag": bool(data.get("anomaly_flag", False)),
                "anomaly_reasons": data.get("anomaly_reasons", []),
                "high_risk_flag": bool(data.get("high_risk_flag", False)),
                "trend_insight": str(data.get("trend_insight", "")),
                "preventive_recommendation": str(data.get("preventive_recommendation", "")),
                "predicted_cost_without_preventive": float(
                    data.get("predicted_cost_without_preventive",
                             row.get("incurred_claims", 0) * 1.1)),
                "predicted_cost_with_preventive": float(
                    data.get("predicted_cost_with_preventive",
                             row.get("incurred_claims", 0) * 0.85)),
                "estimated_savings": float(data.get("estimated_savings", 0)),
            }
        except (json.JSONDecodeError, TypeError, ValueError) as e:
            logger.warning(f"Failed to parse claims LLM response: {e}")
            return self._fallback_claims(row)

    # ------------------------------------------------------------------
    # Rule-based Fallbacks (no LLM)
    # ------------------------------------------------------------------

    def _fallback_renewal(self, row: Dict) -> Dict:
        """Deterministic premium recommendation using actuarial loading factors."""
        lr = row.get("loss_ratio", 0) or 0
        gwp = row.get("gwp_start", 0) or 0
        existing_renewal = row.get("renewal_premium", 0) or 0
        burn_cost = row.get("renewal_burn_cost_per_life", 0) or 0
        lives = row.get("renewal_lives", row.get("lives_start", 1)) or 1

        # Loading factor based on LR
        if lr > 1.2:
            loading = 1.35
            risk_score = 85.0
            risk_cat = "Very High"
        elif lr > 1.0:
            loading = 1.20
            risk_score = 72.0
            risk_cat = "High"
        elif lr > 0.85:
            loading = 1.10
            risk_score = 58.0
            risk_cat = "Medium-High"
        elif lr > 0.70:
            loading = 1.05
            risk_score = 45.0
            risk_cat = "Medium"
        elif lr > 0.50:
            loading = 1.00
            risk_score = 30.0
            risk_cat = "Low-Medium"
        else:
            loading = 0.95
            risk_score = 15.0
            risk_cat = "Low"

        # Base recommended premium = burn cost × lives × loading
        base = burn_cost * lives * loading if burn_cost > 0 else existing_renewal * loading

        under_quote = base > existing_renewal * 1.05
        over_quote  = base < existing_renewal * 0.95

        remark = (
            f"Rule-based assessment: Loss ratio of {lr:.0%} places this policy in the "
            f"'{risk_cat}' risk category. "
            f"Recommended renewal premium of ₹{base:,.0f} reflects a {loading:.0%} loading "
            f"on the renewal burn cost per life. "
            f"{'Under-quoting risk detected — premium requires upward correction. ' if under_quote else ''}"
            f"{'Premium appears over-quoted; consider retention discount. ' if over_quote else ''}"
        )
        return {
            "risk_score": risk_score,
            "risk_category": risk_cat,
            "recommended_premium": round(base, 2),
            "under_quote_risk": under_quote,
            "over_quote_risk": over_quote,
            "ai_remark": remark,
        }

    def _fallback_claims(self, row: Dict) -> Dict:
        """Rule-based claim trend flags when LLM is unavailable."""
        lr = row.get("loss_ratio", 0) or 0
        ic = row.get("incurred_claims", 0) or 0
        bucket = row.get("rule_bucket", "stp")

        anomaly = lr > 1.0
        high_risk = lr > 1.2
        reasons = []
        if lr > 1.0:
            reasons.append(f"Loss ratio {lr:.0%} exceeds 100% — active loss-making policy")
        if lr > 1.5:
            reasons.append("Extreme LR >150% — potential fraud / catastrophic claim investigation required")

        no_preventive = ic * 1.10
        with_preventive = ic * (0.80 if bucket == "preventive" else 0.90)
        savings = no_preventive - with_preventive

        rec = ""
        if bucket == "preventive":
            rec = ("Implement annual health check-ups, chronic disease management programmes "
                   "(diabetes, hypertension, cardiac), lifestyle coaching, and vaccination drives. "
                   "Target high-claim age bands (40–60) with proactive wellness screenings.")
        elif bucket == "referral":
            rec = ("Enrol high-utilisation members in disease management programmes. "
                   "Conduct wellness workshops and recommend preventive screenings.")
        else:
            rec = ("Standard preventive wellness check-ups sufficient. "
                   "Encourage annual health assessments for members aged 35+.")

        return {
            "anomaly_flag": anomaly,
            "anomaly_reasons": reasons,
            "high_risk_flag": high_risk,
            "trend_insight": f"LR={lr:.0%}. Bucket={bucket.upper()}. IC=₹{ic:,.0f}.",
            "preventive_recommendation": rec,
            "predicted_cost_without_preventive": round(no_preventive, 2),
            "predicted_cost_with_preventive": round(with_preventive, 2),
            "estimated_savings": round(savings, 2),
        }
