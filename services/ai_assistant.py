"""100% Offline Rule-Based Tax Explanation Assistant (NO external API calls).

All explanations are generated locally in Python using:
  - Pre-computed deterministic results from `services/tax_engine.py`
  - Verified Indian Income Tax rules stored inside `tax_rules/`

No Gemini API, no external HTTP requests, no internet connection required.
"""

from typing import Any, Optional

PROVIDER_NAME = "Offline Rule-Based Tax Assistant"

# Predefined suggested questions shown as quick-click buttons in the UI.
SUGGESTED_QUESTIONS = [
    {
        "label": "Old vs New Regime",
        "prompt": "Explain Old vs New Tax Regime in simple English for my calculation.",
    },
    {
        "label": "Tax Summary",
        "prompt": "Give me a simple summary of my tax results.",
    },
    {
        "label": "How to Save Tax",
        "prompt": "How can I save more tax on my saved plan?",
    },
    {
        "label": "Section 80C",
        "prompt": "Explain Section 80C deduction rules and my claim.",
    },
    {
        "label": "Section 80D",
        "prompt": "Explain Section 80D health insurance deduction rules.",
    },
    {
        "label": "Section 80CCD(2)",
        "prompt": "Explain Section 80CCD(2) employer NPS deduction.",
    },
    {
        "label": "Section 87A Rebate",
        "prompt": "Explain Section 87A rebate, marginal relief, and 4% cess.",
    },
    {
        "label": "HRA Exemption",
        "prompt": "Explain HRA exemption calculation under Section 10(13A).",
    },
]


def _inr(amount: float) -> str:
    """Format a number in Indian rupee notation (e.g., ₹12,75,000)."""
    try:
        num = round(float(amount))
    except (TypeError, ValueError):
        return "₹0"
    negative = num < 0
    s = str(abs(int(num)))
    if len(s) > 3:
        last_three = s[-3:]
        rest = s[:-3]
        groups = []
        while len(rest) > 2:
            groups.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.append(rest)
        formatted = ",".join(reversed(groups)) + "," + last_three
    else:
        formatted = s
    return f"-₹{formatted}" if negative else f"₹{formatted}"


def _find_deduction_item(regime_result: dict[str, Any], keyword: str) -> Optional[dict[str, Any]]:
    """Find a specific deduction row (e.g., '80C', '80CCD(2)') from a regime result."""
    for item in regime_result.get("deduction_items", []):
        if keyword.lower() in item.get("section", "").lower():
            return item
    return None


def _no_calc_notice() -> str:
    return (
        "No saved tax calculation is selected.\n\n"
        "To see personalized numbers for your plan:\n"
        "1. Open 'Income & Deductions' from the sidebar and run a calculation, OR\n"
        "2. Select an existing saved calculation from the dropdown above."
    )


def _explain_80c(calculation: Optional[dict[str, Any]]) -> str:
    lines = [
        "Section 80C (Old Regime Only — Income-tax Act 2025: Sec 123 & Sch XV):",
        "• Maximum Limit: ₹1,50,000 per financial year (combined with Sec 80CCC & 80CCD(1)).",
        "• Common Eligible Options: EPF, PPF, ELSS mutual funds, Life Insurance premiums, "
        "NSC, Sukanya Samriddhi Yojana (SSY), 5-year tax-saver FD, home loan principal, "
        "and children's tuition fees.",
        "• New Tax Regime: Section 80C is NOT allowed.",
    ]
    if calculation:
        old_r = calculation["results"]["old_regime"]
        item = _find_deduction_item(old_r, "80C (")
        if item:
            unused = max(0.0, float(item["limit"] or 150000) - float(item["allowed"]))
            lines.append(
                f"\nYour Saved Plan ({calculation['financial_year']}):\n"
                f"• Claimed: {_inr(item['claimed'])} | Allowed (Old Regime): {_inr(item['allowed'])} "
                f"| Limit: {_inr(item['limit'] or 150000)}\n"
                f"• Unused 80C Room: {_inr(unused)}"
            )
    else:
        lines.append("\nTip: Select a saved calculation above to see your claimed vs unused 80C amount.")
    return "\n".join(lines)


def _explain_80d(calculation: Optional[dict[str, Any]]) -> str:
    lines = [
        "Section 80D — Health Insurance (Old Regime Only — 2025 Act: Sec 126):",
        "• Self, Spouse & Dependent Children: Up to ₹25,000 (₹50,000 if senior citizen, 60+ yrs).",
        "• Parents: Additional ₹25,000 (₹50,000 if parents are senior citizens, 60+ yrs).",
        "• Preventive Health Check-up: Up to ₹5,000 included inside the above limits.",
        "• Maximum Possible Total: Up to ₹1,00,000 if both self and parents are senior citizens.",
        "• New Tax Regime: Section 80D is NOT allowed.",
    ]
    if calculation:
        old_r = calculation["results"]["old_regime"]
        self_item = _find_deduction_item(old_r, "80D (Health Ins. - Self")
        parents_item = _find_deduction_item(old_r, "80D (Health Ins. - Parents")
        if self_item or parents_item:
            lines.append(f"\nYour Saved Plan ({calculation['financial_year']}):")
            if self_item:
                lines.append(
                    f"• Self/Family — Claimed: {_inr(self_item['claimed'])}, "
                    f"Allowed: {_inr(self_item['allowed'])}, Limit: {_inr(self_item['limit'])}"
                )
            if parents_item:
                lines.append(
                    f"• Parents — Claimed: {_inr(parents_item['claimed'])}, "
                    f"Allowed: {_inr(parents_item['allowed'])}, Limit: {_inr(parents_item['limit'])}"
                )
    else:
        lines.append("\nTip: Select a saved calculation above to check your 80D usage.")
    return "\n".join(lines)


def _explain_80ccd2(calculation: Optional[dict[str, Any]]) -> str:
    lines = [
        "Section 80CCD(2) — Employer NPS Contribution (2025 Act: Sec 124):",
        "• Available in BOTH Old and New Tax Regimes! (One of the few deductions allowed in New Regime.)",
        "• New Regime Limit: Up to 14% of (Basic + DA) for BOTH private and government employees.",
        "• Old Regime Limit: Up to 10% of (Basic + DA) for private employees; 14% for government employees.",
        "• Overall Cap: Combined employer contribution to EPF + NPS + superannuation cannot exceed ₹7,50,000/year.",
        "• This is separate from (and over and above) the ₹1,50,000 Section 80C limit.",
    ]
    if calculation:
        old_item = _find_deduction_item(calculation["results"]["old_regime"], "80CCD(2)")
        new_item = _find_deduction_item(calculation["results"]["new_regime"], "80CCD(2)")
        lines.append(f"\nYour Saved Plan ({calculation['financial_year']}):")
        if old_item:
            lines.append(
                f"• Old Regime — Allowed: {_inr(old_item['allowed'])} (Cap: {_inr(old_item['limit'])})"
            )
        if new_item:
            lines.append(
                f"• New Regime — Allowed: {_inr(new_item['allowed'])} (Cap: {_inr(new_item['limit'])})"
            )
    else:
        lines.append("\nTip: Select a saved calculation above to see your exact 80CCD(2) cap.")
    return "\n".join(lines)


def _explain_87a(calculation: Optional[dict[str, Any]]) -> str:
    lines = [
        "Section 87A Rebate, Marginal Relief & 4% Cess (2025 Act: Sec 156):",
        "• Eligibility: Applies ONLY to RESIDENT individuals (not non-residents).",
        "• Old Tax Regime: Rebate up to ₹12,500 when taxable income ≤ ₹5,00,000 (no marginal relief above ₹5L).",
        "• New Tax Regime (FY 2025-26 & FY 2026-27): Rebate up to ₹60,000 when taxable income ≤ ₹12,00,000. "
        "Combined with ₹75,000 standard deduction, salaried income up to ₹12,75,000 pays ₹0 tax!",
        "• New Tax Regime (FY 2024-25): Rebate up to ₹25,000 when taxable income ≤ ₹7,00,000.",
        "• Marginal Relief: Just above the New Regime rebate threshold (e.g., ₹12L), tax before cess is "
        "capped at the extra income earned above the threshold.",
        "• Health & Education Cess: 4% applies on (Tax after rebate + Surcharge) under both regimes.",
    ]
    if calculation:
        res = calculation["results"]
        old_r = res["old_regime"]
        new_r = res["new_regime"]
        lines.append(
            f"\nYour Saved Plan ({res['display_name']}):\n"
            f"• Old Regime: Slab Tax {_inr(old_r['slab_tax'])} | Rebate {_inr(old_r['rebate_87a'])} | "
            f"Surcharge {_inr(old_r['surcharge'])} | 4% Cess {_inr(old_r['cess'])} | "
            f"Final Tax {_inr(old_r['total_tax'])}\n"
            f"• New Regime: Slab Tax {_inr(new_r['slab_tax'])} | Rebate {_inr(new_r['rebate_87a'])} | "
            f"Marginal Relief {_inr(new_r['rebate_marginal_relief'])} | "
            f"Surcharge {_inr(new_r['surcharge'])} | 4% Cess {_inr(new_r['cess'])} | "
            f"Final Tax {_inr(new_r['total_tax'])}"
        )
    return "\n".join(lines)


def _explain_hra(calculation: Optional[dict[str, Any]]) -> str:
    lines = [
        "HRA Exemption — Section 10(13A) (Old Regime Only):",
        "Your exempt House Rent Allowance is the LOWEST of these three amounts:",
        "1. Actual HRA received from your employer.",
        "2. Annual rent paid minus 10% of (Basic Salary + DA).",
        "3. 50% of (Basic + DA) for Metro cities (Mumbai, Delhi, Kolkata, Chennai) or 40% for Non-Metro.",
        "• New Tax Regime: HRA exemption is NOT allowed.",
    ]
    if calculation:
        hra = calculation["results"]["old_regime"].get("hra_details", {})
        if hra.get("actual_hra", 0) > 0:
            lines.append(
                f"\nYour Saved Plan ({calculation['financial_year']}):\n"
                f"• 1. Actual HRA Received: {_inr(hra['actual_hra'])}\n"
                f"• 2. Rent Paid − 10% of (Basic + DA): {_inr(hra['rent_minus_10_pct'])}\n"
                f"• 3. 50% / 40% of (Basic + DA): {_inr(hra['percent_of_salary'])}\n"
                f"• Exempt HRA Allowed (Old Regime): {_inr(hra['exemption'])}"
            )
        else:
            lines.append(
                "\nYour saved plan currently has ₹0 HRA received. "
                "Update HRA and annual rent paid in the calculator if you pay rent."
            )
    return "\n".join(lines)


def _explain_old_vs_new(calculation: Optional[dict[str, Any]]) -> str:
    if not calculation:
        return (
            "Old vs New Tax Regime (Simple Guide):\n"
            "• New Tax Regime (Default): Lower slab rates, ₹75,000 standard deduction, "
            "and ₹0 tax up to ₹12L taxable income (₹12.75L salaried gross for FY 2025-26 & FY 2026-27) "
            "for resident individuals. Best if you have few deductions.\n"
            "• Old Tax Regime (Optional): Higher slab rates and ₹50,000 standard deduction, "
            "but lets you claim 80C, 80CCD(1B), 80D, HRA, Home Loan interest (24b), 80E, and 80G. "
            "Best when your total deductions are large enough to outweigh the lower New Regime rates.\n"
            "• Tip: Select a saved calculation above to compare your exact Old vs New numbers."
        )

    res = calculation["results"]
    old_r = res["old_regime"]
    new_r = res["new_regime"]
    return (
        f"Old vs New Tax Regime Comparison ({res['display_name']}):\n"
        f"• Gross Annual Income: {_inr(res['gross_total_income'])}\n\n"
        f"Old Tax Regime:\n"
        f"• Total Deductions & Exemptions: {_inr(old_r['total_deductions'])}\n"
        f"• Taxable Income: {_inr(old_r['taxable_income'])}\n"
        f"• Total Annual Tax: {_inr(old_r['total_tax'])} ({old_r['effective_tax_rate']}% effective)\n\n"
        f"New Tax Regime:\n"
        f"• Total Deductions: {_inr(new_r['total_deductions'])}\n"
        f"• Taxable Income: {_inr(new_r['taxable_income'])}\n"
        f"• Total Annual Tax: {_inr(new_r['total_tax'])} ({new_r['effective_tax_rate']}% effective)\n\n"
        f"Result: {res['recommended_regime']} gives the lower estimated tax, "
        f"saving {_inr(res['tax_savings'])} per year (~{_inr(res['tax_savings'] / 12)}/month)."
    )


def _explain_savings(calculation: Optional[dict[str, Any]]) -> str:
    if not calculation:
        return (
            "To generate personalized tax-saving suggestions based on your actual income and "
            "unused deduction limits:\n" + _no_calc_notice()
        )

    recs = calculation.get("recommendations", [])
    if not recs:
        return (
            f"For '{calculation['label']}' ({calculation['results']['display_name']}), "
            "all major configured deduction limits are already fully utilized."
        )

    lines = [
        f"Top Tax-Saving Opportunities for '{calculation['label']}' "
        f"({calculation['results']['display_name']}):"
    ]
    for idx, rec in enumerate(recs[:5], start=1):
        lines.append(
            f"{idx}. {rec['title']} ({rec['regime_scope']}): {rec['description']} "
            f"(Estimated saving: {_inr(rec['estimated_tax_saved'])})"
        )
    lines.append("\nNote: Verify actual eligibility with valid receipts/proofs and incometax.gov.in.")
    return "\n".join(lines)


def _explain_summary(calculation: Optional[dict[str, Any]]) -> str:
    if not calculation:
        return _no_calc_notice()

    res = calculation["results"]
    old_r = res["old_regime"]
    new_r = res["new_regime"]
    best_obj = new_r if new_r["total_tax"] <= old_r["total_tax"] else old_r
    return (
        f"Summary for '{calculation['label']}' ({res['display_name']}):\n"
        f"• Gross Annual Income: {_inr(res['gross_total_income'])}\n"
        f"• Old Regime: Taxable {_inr(old_r['taxable_income'])} → Tax {_inr(old_r['total_tax'])}\n"
        f"• New Regime: Taxable {_inr(new_r['taxable_income'])} → Tax {_inr(new_r['total_tax'])}\n"
        f"• Recommended Option: {res['recommended_regime']} "
        f"(saves {_inr(res['tax_savings'])}/year)\n"
        f"• Estimated Monthly Tax (Recommended): {_inr(best_obj['monthly_tax'])}\n"
        f"• Annual Take-Home Income (Recommended): {_inr(best_obj['net_income_after_tax'])}"
    )


def _explain_other_sections(q: str) -> Optional[str]:
    if "standard deduction" in q or "std ded" in q:
        return (
            "Standard Deduction (Salaried & Pensioners — 2025 Act: Sec 19 / 1961 Act: Sec 16(ia)):\n"
            "• New Tax Regime: ₹75,000 per year (from FY 2024-25 onward).\n"
            "• Old Tax Regime: ₹50,000 per year.\n"
            "• Automatically applied by the calculator and capped at your gross salary."
        )
    if "24b" in q or "24(b)" in q or "home loan" in q:
        return (
            "Section 24(b) — Home Loan Interest (Old Regime Only):\n"
            "• Up to ₹2,00,000 per year on interest paid for a self-occupied residential property.\n"
            "• Principal repayment is covered separately under Section 80C (within ₹1,50,000).\n"
            "• Not available for self-occupied property under the New Tax Regime."
        )
    if "80ccd(1b)" in q or "80ccd1b" in q:
        return (
            "Section 80CCD(1B) — Self NPS Contribution (Old Regime Only):\n"
            "• Additional deduction up to ₹50,000 for voluntary Tier-I NPS contributions.\n"
            "• Over and above the ₹1,50,000 Section 80C limit."
        )
    if "80tta" in q or "80ttb" in q or "savings interest" in q:
        return (
            "Sections 80TTA & 80TTB — Interest Income (Old Regime Only):\n"
            "• Section 80TTA (Below 60 yrs): Up to ₹10,000 on savings bank interest only.\n"
            "• Section 80TTB (Senior Citizens 60+): Up to ₹50,000 on savings, FD & RD interest."
        )
    if "deduction" in q and ("rule" in q or "all" in q or "list" in q):
        return (
            "Quick Deduction Rules Guide:\n"
            "• Standard Deduction: ₹75,000 (New) / ₹50,000 (Old)\n"
            "• Sec 80C (Old only): Max ₹1,50,000\n"
            "• Sec 80CCD(1B) (Old only): Max ₹50,000\n"
            "• Sec 80CCD(2) (Both Regimes): Employer NPS (14% New / 10% pvt or 14% govt Old)\n"
            "• Sec 80D (Old only): Health Ins. ₹25,000 self + ₹25,000 parents (₹50,000 senior each)\n"
            "• Sec 24(b) (Old only): Home loan interest up to ₹2,00,000\n"
            "• HRA Sec 10(13A) (Old only): Lowest of actual HRA, rent − 10% Basic+DA, or 50%/40% Basic+DA\n"
            "• Sec 80TTA / 80TTB (Old only): ₹10,000 / ₹50,000"
        )
    return None


def explain_tax_offline(
    question: str,
    calculation: Optional[dict[str, Any]] = None,
) -> dict[str, str]:
    """Answer predefined tax questions purely offline using deterministic data.

    Never makes any HTTP/network call and never invents tax figures.
    """
    raw = (question or "").strip()
    if not raw:
        return {
            "answer": "Please type a tax question or click one of the suggested-question buttons above.",
            "provider": PROVIDER_NAME,
            "notice": "No question received.",
        }

    q = raw.lower()
    base_notice = (
        "Generated locally in Python using your saved tax engine results (no internet required)."
        if calculation
        else "Generated locally using verified Indian income tax rules (no internet required)."
    )

    # Specific statutory section intents first so keywords never collide
    if "80ccd(2)" in q or "80ccd2" in q or "employer nps" in q:
        answer = _explain_80ccd2(calculation)
    elif "80c" in q:
        answer = _explain_80c(calculation)
    elif "80d" in q or "health insurance" in q or "medical" in q:
        answer = _explain_80d(calculation)
    elif "87a" in q or "156" in q or "rebate" in q or "marginal relief" in q or "cess" in q or "surcharge" in q:
        answer = _explain_87a(calculation)
    elif "hra" in q or "10(13a)" in q or "rent" in q:
        answer = _explain_hra(calculation)
    elif any(k in q for k in ("old vs new", "old and new", "better", "compare", "differ", "choose", "which regime", "why")):
        answer = _explain_old_vs_new(calculation)
    elif any(k in q for k in ("save", "saving", "reduce", "optimis", "optimiz", "tip", "recommend", "invest")):
        answer = _explain_savings(calculation)
    elif any(k in q for k in ("summary", "result", "overview", "my tax", "total tax", "take-home", "monthly tax")):
        answer = _explain_summary(calculation)
    else:
        other = _explain_other_sections(q)
        if other:
            answer = other
        else:
            answer = (
                "I couldn't match that question to a predefined offline tax topic.\n\n"
                "To avoid inventing inaccurate advice, here are the topics I can explain reliably:\n"
                "• Old vs New Tax Regime comparison\n"
                "• Your tax summary & monthly take-home\n"
                "• How to save more tax (from your saved plan)\n"
                "• Section 80C, Section 80D, Section 80CCD(2), Section 87A rebate / 4% cess, and HRA\n"
                "• Standard Deduction, Section 24(b), Section 80CCD(1B), and Sections 80TTA/80TTB\n\n"
                "Click any suggested-question button above to get an instant explanation!"
            )
            base_notice = "Topic not matched in offline knowledge base — showing supported topics."

    return {
        "answer": answer,
        "provider": PROVIDER_NAME,
        "notice": base_notice,
    }
